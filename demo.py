#!/usr/bin/env python
# coding=utf-8
import os
import sys
import time
import threading
import wave

try:
    import nls
except ImportError:
    print("❌ 错误: 未找到 nls 模块。请确保已安装阿里云 NLS SDK。")
    sys.exit(1)

# ================= 您的配置 =================
URL = "wss://nls-gateway-cn-shanghai.aliyuncs.com/ws/v1"
TOKEN = "488ac75ba46c4363917a74d3737f9f60"   
APPKEY = "gpHnIQJ5eSz6gslN" 
# ============================================

class TestSr:
    def __init__(self, tid, test_file):
        # 修复 1: 移除双下划线，避免 Python 名称修饰导致外部无法访问
        self.worker_thread = threading.Thread(target=self.__test_run)
        self.__id = tid
        self.__test_file = test_file
        self.__data = b""
        self.__sr = None

    def loadfile(self, filename):
        if not os.path.exists(filename):
            print(f"[{self.__id}] ❌ 错误: 找不到文件 {filename}")
            sys.exit(1)
        
        try:
            with wave.open(filename, 'rb') as wf:
                params = wf.getparams()
                print(f"[{self.__id}] 🎵 音频信息: 声道={params.nchannels}, 位宽={params.sampwidth*8}bit, 采样率={params.framerate}Hz")
                
                # 计算音频时长 (字节数 / (采样率 * 声道数 * 每样本字节数))
                duration = len(wf.readframes(params.nframes)) / (params.framerate * params.nchannels * params.sampwidth)
                print(f"[{self.__id}] ⏱️ 音频时长: {duration:.2f} 秒")
                
                # 修复 2: 严格拦截超长音频，避免触发 TOO_LONG_SPEECH
                if duration > 60:
                    print(f"[{self.__id}] ❌ 致命错误: 音频时长 ({duration:.2f}秒) 超过了一句话识别的 60 秒限制！")
                    print(f"[{self.__id}] 💡 解决方案: 请使用 ffmpeg 截取前 60 秒，或改用阿里云【录音文件识别】服务。")
                    sys.exit(1)
                
                if params.framerate != 16000 or params.nchannels != 1 or params.sampwidth != 2:
                    print(f"[{self.__id}] ⚠️ 警告: 格式非推荐标准，可能影响识别效果。")
                
                # 重新读取数据 (因为上面 readframes 已经移动了文件指针，这里简化处理，直接重新 open 读取)
                wf.rewind()
                self.__data = wf.readframes(params.nframes)
                print(f"[{self.__id}] 📦 成功加载纯音频数据，大小: {len(self.__data)} 字节")
                
        except wave.Error as e:
            print(f"[{self.__id}] ⚠️ 解析 WAV 失败 ({e})，尝试作为原始二进制读取...")
            with open(filename, "rb") as f:
                self.__data = f.read()

    def start(self):
        self.loadfile(self.__test_file)
        self.worker_thread.start()

    def join(self):
        """提供公开的 join 方法，方便主线程等待"""
        self.worker_thread.join()

    def test_on_start(self, message, *args):
        print(f"[{self.__id}] ▶️ on_start: {message}")

    def test_on_error(self, message, *args):
        print(f"[{self.__id}] ❌ on_error: {message}, args: {args}")

    def test_on_close(self, *args):
        print(f"[{self.__id}] 🔒 on_close: args: {args}")

    def test_on_result_chg(self, message, *args):
        print(f"[{self.__id}] 📝 on_result_changed: {message}")

    def test_on_completed(self, message, *args):
        print(f"[{self.__id}] ✅ on_completed: message: {message}")

    def __test_run(self):
        print(f"[{self.__id}] 🚀 线程启动..")
        
        self.__sr = nls.NlsSpeechRecognizer(
            url=URL,
            token=TOKEN,
            appkey=APPKEY,
            on_start=self.test_on_start,
            on_result_changed=self.test_on_result_chg,
            on_completed=self.test_on_completed,
            on_error=self.test_on_error,
            on_close=self.test_on_close,
            callback_args=[self.__id]
        )

        try:
            print(f"[{self.__id}] 🔗 正在建立 WebSocket 连接...")
            self.__sr.start(aformat="wav", ex={"hello": 123})
            
            chunk_size = 3200 
            for i in range(0, len(self.__data), chunk_size):
                chunk = self.__data[i:i + chunk_size]
                self.__sr.send_audio(chunk)
                time.sleep(0.01)

            r = self.__sr.stop()
            print(f"[{self.__id}] 🛑 已发送停止指令，返回值: {r}")
            time.sleep(1.5) # 等待回调
            
        except Exception as e:
            print(f"[{self.__id}] 💥 运行过程中发生异常: {e}")
        finally:
            print(f"[{self.__id}] 🏁 线程执行完毕。")


def main():
    print("\n" + "="*50)
    print("开始执行语音识别任务...")
    print("="*50 + "\n")
    
    # ⚠️ 请确保这里使用的是时长 < 60秒 的音频文件！
    # 如果您刚刚用 ffmpeg 截取了音频，请改为 "audio_short.wav"
    t = TestSr("Thread_0", "audio.wav")
    t.start()
    
    # 修复 3: 使用公开的 join 方法
    t.join()
    
    print("\n🎉 识别任务已完成！")


if __name__ == "__main__":
    nls.enableTrace(False)
    main()