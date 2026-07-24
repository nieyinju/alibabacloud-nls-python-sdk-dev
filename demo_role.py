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
        # 定义该线程专属的日志文件，按线程/任务区分
        self.__log_file = f"transcription_{tid}.txt"
        # 每次运行初始化文件
        with open(self.__log_file, "w", encoding="utf-8") as f:
            f.write(f"--- 识别任务 {tid} 开始 ---\n")
   
    def loadfile(self, filename):
        with open(filename, "rb") as f:
            self.__data = f.read()
    
    def start(self):
        self.loadfile(self.__test_file)
        self.__th.start()

    def test_on_sentence_begin(self, message, *args):
        pass # 简化输出，避免终端刷屏

    def test_on_sentence_end(self, message, *args):
        try:
            # 1. 解析返回的 JSON 消息
            msg_dict = json.loads(message)
            payload = msg_dict.get("payload", {})
            result_text = payload.get("result", "")
            
            if not result_text:
                return

            # 2. 基于文本内容的简单说话人推断 (Heuristic)
            # 注意：因为标准实时API不支持原生角色分离，这是实时场景下的变通方案
            speaker = "【未知说话人】"
            if "医生" in result_text or "医师" in result_text or "过敏" in result_text:
                speaker = "【医生】"
            elif "家属" in result_text or "旁观者" in result_text:
                speaker = "【家属】"
            elif "欢迎" in result_text or "演播室" in result_text or "主持" in result_text or "聊一聊天" in result_text:
                speaker = "【主持人/工作人员】"
            
            # 3. 格式化日志
            log_line = f"{speaker}: {result_text}\n"
            print(f"实时识别 -> {log_line.strip()}")
            
            # 4. 实时追加保存到 TXT 文件
            with open(self.__log_file, "a", encoding="utf-8") as f:
                f.write(log_line)
                
        except Exception as e:
            print(f"解析或保存句子结束时出错: {e}")
            print("原始 message: {}".format(message))

    def test_on_start(self, message, *args):
        print("test_on_start: 识别会话已开始")

    def test_on_error(self, message, *args):
        print("on_error args=>{}".format(args))

    def test_on_close(self, *args):
        print("on_close: 连接已关闭")

    def test_on_result_chg(self, message, *args):
        # 中间结果变化，为保持终端整洁已静默，如需调试可取消注释
        # print("test_on_chg:{}".format(message))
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
        r = sr.start(
            aformat="pcm",
            enable_intermediate_result=True,
            enable_punctuation_prediction=True,
            enable_inverse_text_normalization=True
            # 注：此处无法添加角色分离参数，因官方 ISI 实时接口不支持该功能
        )

        self.__slices = zip(*(iter(self.__data),) * 640)
        for i in self.__slices:
            sr.send_audio(bytes(i))
            time.sleep(0.01)

        sr.ctrl(ex={"test":"tttt"})
        time.sleep(1)

        r = sr.stop()
        print("{}: sr stopped:{}".format(self.__id, r))
        
        # 任务结束时写入结尾标记
        with open(self.__log_file, "a", encoding="utf-8") as f:
            f.write(f"--- 识别任务 {self.__id} 结束 ---\n")
        time.sleep(1)

def multiruntest(num=1):
    for i in range(0, num):
        name = "thread" + str(i)
        t = TestSt(name, "audio_16k.wav")
        t.start()

if __name__ == "__main__":
    nls.enableTrace(False)
    multiruntest(1)