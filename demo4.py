import time
import threading
import sys
import json
import os
import nls

URL = "wss://nls-gateway-cn-shanghai.aliyuncs.com/ws/v1"
# 注意：请妥善保管您的 Token 和 Appkey，避免泄露
TOKEN = "488ac75ba46c4363917a74d3737f9f60"   
APPKEY = "gpHnIQJ5eSz6gslN" 

class TestSt:
    def __init__(self, tid, test_file):
        self.__th = threading.Thread(target=self.__test_run)
        self.__id = tid
        self.__test_file = test_file
        self.__log_file = f"transcription_{tid}.txt"
        
        # 初始化患者计数器
        self.__current_patient_id = 1
        
        with open(self.__log_file, "w", encoding="utf-8") as f:
            f.write(f"--- 识别任务 {tid} 开始 ---\n")
   
    def loadfile(self, filename):
        with open(filename, "rb") as f:
            self.__data = f.read()
    
    def start(self):
        self.loadfile(self.__test_file)
        self.__th.start()

    def test_on_sentence_begin(self, message, *args):
        pass 

    def test_on_sentence_end(self, message, *args):
        try:
            msg_dict = json.loads(message)
            payload = msg_dict.get("payload", {})
            result_text = payload.get("result", "").strip()
            
            if not result_text:
                return

            # 1. 医生特征关键词 (可根据实际场景补充)
            doctor_keywords = [
                "医生", "医师", "大夫", "哪里不舒服", "症状", "诊断", 
                "处方", "开药", "检查", "听诊", "血压", "体温", 
                "建议您", "按时服药", "复查", "忌口"
            ]
            
            # 2. 判断是否为医生
            is_doctor = any(kw in result_text for kw in doctor_keywords)
            
            if is_doctor:
                speaker = "【医生】"
            else:
                # 3. 判断是否需要切换到下一个患者
                # 触发条件：包含"下一位"、"下一个"，或者以"我叫"、"我是"开头(通常是新患者自我介绍)
                new_patient_triggers = ["下一位", "下一个", "换下一个"]
                is_new_patient = any(kw in result_text for kw in new_patient_triggers) or \
                                 result_text.startswith("我叫") or \
                                 result_text.startswith("我是")
                
                if is_new_patient:
                    # 避免连续触发，简单判断：如果当前句子已经包含了编号，就不再增加
                    if f"患者{self.__current_patient_id}" not in result_text:
                        self.__current_patient_id += 1
                
                speaker = f"【患者{self.__current_patient_id}】"
            
            # 4. 格式化日志
            log_line = f"{speaker}: {result_text}\n"
            print(f"实时识别 -> {log_line.strip()}")
            
            # 5. 实时追加保存到 TXT 文件
            with open(self.__log_file, "a", encoding="utf-8") as f:
                f.write(log_line)
                
        except Exception as e:
            print(f"解析或保存句子结束时出错: {e}")
            print("原始 message: {}".format(message))

    def test_on_start(self, message, *args):
        print("test_on_start: 识别会话已开始")

    def test_on_error(self, message, *args):
        # ✅ 修改点 1：打印完整的 message，这才是服务端返回的真实错误原因
        print(f"❌ on_error 发生! 错误信息: {message}")
        print(f"on_error args=> {args}")

    def test_on_close(self, *args):
        print("on_close: 连接已关闭")

    def test_on_result_chg(self, message, *args):
        pass

    def test_on_completed(self, message, *args):
        print("on_completed: 识别任务完成")

    def __test_run(self):
        print("thread:{} start..".format(self.__id))
        sr = nls.NlsSpeechTranscriber(
                    url=URL,
                    token=TOKEN,
                    appkey=APPKEY,
                    on_sentence_begin=self.test_on_sentence_begin,
                    on_sentence_end=self.test_on_sentence_end,
                    on_start=self.test_on_start,
                    on_result_changed=self.test_on_result_chg,
                    on_completed=self.test_on_completed,
                    on_error=self.test_on_error,
                    on_close=self.test_on_close,
                    callback_args=[self.__id]
                )

        print("{}: session start".format(self.__id))
        
        # ✅ 修正点：将高级参数放入 params 字典中传递
        # max_sentence_silence: 单句最大静音时长(毫秒)，设为 5000 (5秒)
        # enable_semantic_sentence_detection: 开启语义断句
        params = {
            "max_sentence_silence": 5000,
            "enable_semantic_sentence_detection": True
        }

        r = sr.start(
            aformat="pcm",
            enable_intermediate_result=True,
            enable_punctuation_prediction=True,
            enable_inverse_text_normalization=True,
            params=params  # <--- 这里使用 params 传递额外参数
        )

        # ✅ 优化音频发送速率：16k 16bit 单声道 PCM，640字节 = 20ms
        chunk_size = 640
        data_length = len(self.__data)
        
        for i in range(0, data_length, chunk_size):
            chunk = self.__data[i : i + chunk_size]
            sr.send_audio(chunk)
            time.sleep(0.02)  # 20ms 的休眠，匹配真实语速

        # 音频发送完毕，主动发送控制指令告知服务端结束
        print("{}: 音频发送完毕，准备停止...".format(self.__id))
        sr.ctrl(ex={"test":"tttt"})
        time.sleep(0.5) 

        r = sr.stop()
        print("{}: sr stopped:{}".format(self.__id, r))
        
        with open(self.__log_file, "a", encoding="utf-8") as f:
            f.write(f"--- 识别任务 {self.__id} 结束 ---\n")
        time.sleep(1)

def multiruntest(num=1):
    for i in range(0, num):
        name = "thread" + str(i)
        t = TestSt(name, "output_007.wav") # 保持您最新的文件名
        t.start()

if __name__ == "__main__":
    nls.enableTrace(False)
    multiruntest(1)