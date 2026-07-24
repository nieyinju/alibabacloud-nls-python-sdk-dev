import time
import threading
import sys
import json
import logging
import os

import nls

URL = "wss://nls-gateway-cn-shanghai.aliyuncs.com/ws/v1"
# ⚠️ 安全提示：建议定期轮换 Token，避免硬编码泄露
TOKEN = "488ac75ba46c4363917a74d3737f9f60"   
APPKEY = "gpHnIQJ5eSz6gslN" 

class TestSt:
    def __init__(self, tid, test_file):
        self.__id = tid
        self.__test_file = test_file
        
        # 1. 初始化专属日志记录器 (同时输出到控制台和文件)
        self.logger = self._setup_logger(tid)
        
        self.__th = threading.Thread(target=self.__test_run)
        self.__data = b""
   
    def _setup_logger(self, thread_id):
        """配置双路日志：控制台 + TXT文件"""
        logger = logging.getLogger(f"ASR_{thread_id}")
        logger.setLevel(logging.DEBUG) # 捕获所有级别的日志
        
        # 避免重复添加 handler
        if not logger.handlers:
            # 路经 1: 控制台输出 (StreamHandler)
            ch = logging.StreamHandler(sys.stdout)
            ch.setLevel(logging.INFO) # 控制台显示 INFO 及以上级别
            
            # 路经 2: 文件输出 (FileHandler)，实时保存到 txt
            log_filename = f"asr_output_{thread_id}.txt"
            fh = logging.FileHandler(log_filename, mode='a', encoding='utf-8')
            fh.setLevel(logging.DEBUG) # 文件保存所有详细信息（包括中间变化）
            
            # 统一日志格式
            formatter = logging.Formatter('%(asctime)s | %(levelname)-8s | %(message)s')
            ch.setFormatter(formatter)
            fh.setFormatter(formatter)
            
            logger.addHandler(ch)
            logger.addHandler(fh)
            
        return logger

    def loadfile(self, filename):
        with open(filename, "rb") as f:
            self.__data = f.read()
    
    def start(self):
        self.loadfile(self.__test_file)
        self.__th.start()

    # ================= 回调函数 =================

    def test_on_start(self, message, *args):
        self.logger.info(f"🚀 识别会话已开始: {message}")

    def test_on_sentence_begin(self, message, *args):
        # 句子开始，记录 DEBUG 级别，避免控制台过度刷屏，但会完整保存在 TXT 中
        self.logger.debug(f"▶️ 句子开始: {message}")

    def test_on_result_chg(self, message, *args):
        # 中间识别结果变化
        self.logger.debug(f"🔄 中间结果: {message}")

    def test_on_sentence_end(self, message, *args):
        """句子结束：提取文本，尝试按人分类，并保存"""
        try:
            msg_dict = json.loads(message)
            payload = msg_dict.get("payload", {})
            result_text = payload.get("result", "")
            
            if not result_text:
                return

            # --- 核心：基于文本内容的说话人启发式推断 ---
            speaker = "未知说话人"
            if "医生" in result_text or "医师" in result_text or "过敏" in result_text:
                speaker = "👨‍⚕️ 医生"
            elif "家属" in result_text or "旁观者" in result_text:
                speaker = "👨‍👩‍👧 家属"
            elif "欢迎" in result_text or "演播室" in result_text or "主持" in result_text or "聊天" in result_text:
                speaker = "🎙️ 主持人/工作人员"
            
            # 1. 高亮输出分类后的最终结果 (INFO级别，控制台和文件都会清晰显示)
            self.logger.info(f"✅ [{speaker}] 最终识别: {result_text}")
            
            # 2. 保留原始 JSON 记录 (DEBUG级别，仅保存在文件中，方便后续排查或二次开发)
            self.logger.debug(f"   └─ 原始 SentenceEnd JSON: {message}")
            
        except Exception as e:
            self.logger.error(f"❌ 解析句子结束时出错: {e} | 原始消息: {message}")

    def test_on_completed(self, message, *args):
        self.logger.info(f"🏁 识别任务完成: {message}")

    def test_on_error(self, message, *args):
        self.logger.error(f"⚠️ 识别发生错误: {message} | args: {args}")

    def test_on_close(self, *args):
        self.logger.info(f"🔌 连接已关闭: {args}")

    # ================= 线程运行逻辑 =================

    def __test_run(self):
        self.logger.info(f"--- 线程 {self.__id} 启动 ---")
        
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

        self.logger.info(f"📡 正在建立 Session...")
        r = sr.start(
            aformat="pcm",
            enable_intermediate_result=True,
            enable_punctuation_prediction=True,
            enable_inverse_text_normalization=True
        )

        # 分片发送音频
        self.__slices = zip(*(iter(self.__data),) * 640)
        for i in self.__slices:
            sr.send_audio(bytes(i))
            time.sleep(0.01)

        sr.ctrl(ex={"test":"tttt"})
        time.sleep(1)

        r = sr.stop()
        self.logger.info(f"🛑 识别器已停止: {r}")
        self.logger.info(f"--- 线程 {self.__id} 结束，结果已保存至 asr_output_{self.__id}.txt ---")
        time.sleep(1)


def multiruntest(num=1):
    for i in range(0, num):
        name = "thread" + str(i)
        t = TestSt(name, "audio_16k.wav")
        t.start()

if __name__ == "__main__":
    # 关闭 SDK 自身的底层 trace，保持输出整洁
    nls.enableTrace(False)
    multiruntest(1)