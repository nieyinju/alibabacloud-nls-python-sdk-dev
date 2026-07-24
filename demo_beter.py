import time
import threading
import sys
import json
import os
import nls
from collections import deque  # 新增：用于滑动窗口

URL = "wss://nls-gateway-cn-shanghai.aliyuncs.com/ws/v1"
TOKEN = "488ac75ba46c4363917a74d3737f9f60"   
APPKEY = "gpHnIQJ5eSz6gslN"

class TestSt:
    def __init__(self, tid, test_file, segment_index=0, total_segments=1, speaker_history=None):
        """
        新增参数：
        - segment_index: 当前是第几个片段（从0开始）
        - total_segments: 总共多少个片段
        - speaker_history: 从上一个片段继承的说话人状态
        """
        self.__th = threading.Thread(target=self.__test_run)
        self.__id = tid
        self.__test_file = test_file
        self.__segment_index = segment_index
        self.__total_segments = total_segments
        
        # 日志文件命名：如果是多片段，按片段编号区分
        if total_segments > 1:
            self.__log_file = f"transcription_{tid}_seg{segment_index}.txt"
        else:
            self.__log_file = f"transcription_{tid}.txt"
        
        # ========== 改进1：继承或初始化患者计数器 ==========
        if speaker_history:
            self.__current_patient_id = speaker_history.get("patient_id", 1)
            self.__last_speaker = speaker_history.get("last_speaker", "unknown")
            self.__dialogue_history = deque(speaker_history.get("history", []), maxlen=50)
        else:
            self.__current_patient_id = 1
            self.__last_speaker = "unknown"
            self.__dialogue_history = deque(maxlen=50)  # 保留最近50句用于上下文判断
        
        # ========== 改进2：说话人特征库（权重化） ==========
        self.speaker_features = {
            "doctor": {
                "keywords": [
                    ("哪里不舒服", 3), ("症状", 2), ("诊断", 3), ("处方", 3),
                    ("开药", 2), ("检查", 2), ("听诊", 2), ("血压", 2), ("体温", 2),
                    ("建议您", 2), ("按时服药", 3), ("复查", 2), ("忌口", 2),
                    ("过敏", 2), ("病史", 2), ("服用", 1), ("剂量", 2),
                    ("先去做", 2), ("结果出来", 2), ("注意饮食", 2),
                    ("还有别的不舒服", 2), ("多久了", 2), ("疼痛", 1),
                    ("这样啊", 1), ("好的", 0.5), ("嗯", 0.3),
                ],
                # 医生的句式特征
                "patterns": [
                    r".*[请|要|去].*检查.*",  # 指令式
                    r".*建议.*",               # 建议式
                    r".*需要.*",               # 判断式
                    r".*[多少|多久|什么].*",    # 问诊式提问
                ],
                # 医生通常句子较短、有停顿
                "avg_length": (3, 25),  # 医生句子平均字数范围
            },
            "patient": {
                "keywords": [
                    ("疼", 2), ("痛", 2), ("不舒服", 2), ("难受", 2),
                    ("发烧", 2), ("咳嗽", 2), ("头晕", 2), ("恶心", 2),
                    ("拉肚子", 2), ("失眠", 2), ("胸闷", 2),
                    ("大概", 1), ("好像", 1), ("可能", 1),
                    ("一直", 1), ("最近", 1), ("以前", 1),
                    ("吃了药", 2), ("没效果", 2), ("越来越严重", 2),
                    ("担心", 1), ("害怕", 1),
                ],
                # 患者的句式特征
                "patterns": [
                    r"我.*[感觉|觉得|好像].*",  # 主观感受
                    r".*[有|没有].*[疼|痛|不舒服].*",  # 症状描述
                    r".*大概.*[天|周|月|年].*",  # 时间描述模糊
                ],
                "avg_length": (5, 40),  # 患者句子通常更长、描述更详细
            }
        }
        
        # 初始化日志
        with open(self.__log_file, "w", encoding="utf-8") as f:
            if total_segments > 1:
                f.write(f"--- 识别任务 {tid} 片段 {segment_index}/{total_segments-1} 开始 ---\n")
            else:
                f.write(f"--- 识别任务 {tid} 开始 ---\n")
    
    def get_speaker_history(self):
        """返回当前状态，供下一个片段继承"""
        return {
            "patient_id": self.__current_patient_id,
            "last_speaker": self.__last_speaker,
            "history": list(self.__dialogue_history)
        }
   
    def loadfile(self, filename):
        with open(filename, "rb") as f:
            self.__data = f.read()
    
    def start(self):
        self.loadfile(self.__test_file)
        self.__th.start()

    def test_on_sentence_begin(self, message, *args):
        pass 

    # ========== 改进3：多维度说话人识别 ==========
    def _calculate_speaker_score(self, text):
        """
        基于文本特征计算医生和患者的得分
        返回: ("doctor"|"patient", confidence_score)
        """
        import re
        
        text_len = len(text)
        doctor_score = 0
        patient_score = 0
        
        # 1. 关键词权重匹配
        for keyword, weight in self.speaker_features["doctor"]["keywords"]:
            if keyword in text:
                doctor_score += weight
        
        for keyword, weight in self.speaker_features["patient"]["keywords"]:
            if keyword in text:
                patient_score += weight
        
        # 2. 句式模式匹配
        for pattern in self.speaker_features["doctor"]["patterns"]:
            if re.search(pattern, text):
                doctor_score += 2
        
        for pattern in self.speaker_features["patient"]["patterns"]:
            if re.search(pattern, text):
                patient_score += 2
        
        # 3. 句子长度特征
        doc_min, doc_max = self.speaker_features["doctor"]["avg_length"]
        pat_min, pat_max = self.speaker_features["patient"]["avg_length"]
        
        if doc_min <= text_len <= doc_max:
            doctor_score += 1
        if pat_min <= text_len <= pat_max:
            patient_score += 1
        
        # 4. 语气词分析
        # 医生常用简短回应
        if text in ["嗯", "啊", "哦", "好", "好的", "行"]:
            doctor_score += 2
        # 患者较少这样简短回应
        if text_len <= 3 and text not in ["没有", "是的", "对"]:
            doctor_score += 1
        
        # 5. 问句特征（医生更常提问）
        if "?" in text or "？" in text or any(q in text for q in ["吗", "呢", "什么", "多少", "哪里"]):
            # 但患者也会问"医生我这个严重吗"
            if any(kw in text for kw in ["医生", "大夫"]):
                patient_score += 1  # 患者向医生提问
            else:
                doctor_score += 2   # 医生问诊
        
        # 6. 第一人称判断
        if text.startswith("我"):
            patient_score += 1  # 患者自我介绍/描述
        
        # 7. 指令性词汇
        if any(cmd in text for cmd in ["去", "做", "查", "吃", "喝", "注意", "不要"]):
            doctor_score += 1.5
        
        return ("doctor", doctor_score) if doctor_score >= patient_score else ("patient", patient_score)

    def _detect_speaker_change(self, text):
        """
        检测是否应该切换患者
        返回: (should_change, new_patient_id)
        """
        # 明确的切换信号
        change_signals = ["下一位", "下一个", "请进", "到你了", "进来吧"]
        # 患者自我介绍信号
        self_intro = ["我叫", "我是", "我姓", "我的名字是"]
        
        # 检查是否是明确的切换信号
        has_change_signal = any(sig in text for sig in change_signals)
        
        # 检查是否是新患者自我介绍
        is_self_intro = any(intro in text for intro in self_intro)
        
        # 如果是自我介绍，且上一个说话人是医生（医生叫号后患者进来），则切换
        if is_self_intro and self.__last_speaker == "doctor":
            # 检查是否已经为这个患者分配过ID
            patient_marker = f"患者{self.__current_patient_id}"
            # 如果这句话里已经有当前患者标记，说明是同一个患者
            if patient_marker not in text:
                return True, self.__current_patient_id + 1
        
        if has_change_signal:
            return True, self.__current_patient_id + 1
            
        return False, self.__current_patient_id

    def test_on_sentence_end(self, message, *args):
        try:
            msg_dict = json.loads(message)
            payload = msg_dict.get("payload", {})
            result_text = payload.get("result", "").strip()
            
            if not result_text:
                return

            # ========== 改进4：上下文感知的说话人判断 ==========
            
            # 步骤1：计算当前句子的说话人得分
            speaker_type, confidence = self._calculate_speaker_score(result_text)
            
            # 步骤2：考虑上下文（轮替规律：医生-患者-医生-患者）
            # 如果上一句是医生，当前更可能是患者，反之亦然
            if self.__last_speaker == "doctor" and confidence < 3:
                # 上一句是医生，当前句特征不明显，倾向判断为患者
                speaker_type = "patient"
            elif self.__last_speaker == "patient" and confidence < 3:
                # 上一句是患者，当前句特征不明显，倾向判断为医生
                speaker_type = "doctor"
            
            # 步骤3：检测患者切换
            should_change, new_id = self._detect_speaker_change(result_text)
            if should_change:
                self.__current_patient_id = new_id
                # 切换后，说"下一位"的是医生，新患者下一句才开始
                if any(sig in result_text for sig in ["下一位", "下一个", "请进"]):
                    speaker_type = "doctor"
            
            # 步骤4：格式化输出
            if speaker_type == "doctor":
                speaker_label = "【医生】"
            else:
                speaker_label = f"【患者{self.__current_patient_id}】"
            
            # 更新状态
            self.__last_speaker = speaker_type
            
            # 记录到历史（用于调试和后续分析）
            self.__dialogue_history.append({
                "text": result_text,
                "speaker": speaker_type,
                "confidence": confidence
            })
            
            # 格式化日志
            log_line = f"{speaker_label}: {result_text}\n"
            print(f"实时识别 -> {log_line.strip()} (置信度: {confidence:.1f})")
            
            # 实时追加保存到 TXT 文件
            with open(self.__log_file, "a", encoding="utf-8") as f:
                f.write(log_line)
                
        except Exception as e:
            print(f"解析或保存句子结束时出错: {e}")
            print("原始 message: {}".format(message))

    def test_on_start(self, message, *args):
        print("test_on_start: 识别会话已开始")

    def test_on_error(self, message, *args):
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
        
        params = {
            "max_sentence_silence": 5000,
            "enable_semantic_sentence_detection": True
        }

        r = sr.start(
            aformat="pcm",
            enable_intermediate_result=True,
            enable_punctuation_prediction=True,
            enable_inverse_text_normalization=True,
            params=params
        )

        chunk_size = 640
        data_length = len(self.__data)
        
        for i in range(0, data_length, chunk_size):
            chunk = self.__data[i : i + chunk_size]
            sr.send_audio(chunk)
            time.sleep(0.02)

        print("{}: 音频发送完毕，准备停止...".format(self.__id))
        sr.ctrl(ex={"test":"tttt"})
        time.sleep(0.5) 

        r = sr.stop()
        print("{}: sr stopped:{}".format(self.__id, r))
        
        with open(self.__log_file, "a", encoding="utf-8") as f:
            f.write(f"--- 识别任务 {self.__id} 结束 ---\n")
        time.sleep(1)


# ========== 改进5：支持多片段的批量处理 ==========
def split_audio_file(input_file, segment_duration_sec=55):
    """
    将长音频文件切分为多个片段（每段略小于1分钟）
    返回: [(segment_file, start_time), ...]
    注意：需要安装 pydub: pip install pydub
    """
    try:
        from pydub import AudioSegment
    except ImportError:
        print("请先安装 pydub: pip install pydub")
        print("同时需要安装 ffmpeg: brew install ffmpeg (mac) 或 apt-get install ffmpeg (linux)")
        return [(input_file, 0)]  #  fallback：不分割
    
    audio = AudioSegment.from_wav(input_file)
    
    # 转换为16kHz单声道PCM（阿里云要求）
    audio = audio.set_frame_rate(16000).set_channels(1).set_sample_width(2)
    
    segment_ms = segment_duration_sec * 1000
    segments = []
    
    for i, start in enumerate(range(0, len(audio), segment_ms)):
        segment = audio[start:start + segment_ms]
        # 添加小重叠（500ms）避免句子被截断
        if start > 0:
            overlap = audio[max(0, start-500):start]
            segment = overlap + segment
        
        seg_file = f"temp_segment_{i}.wav"
        segment.export(seg_file, format="wav")
        segments.append((seg_file, start / 1000))
        print(f"生成片段 {i}: {seg_file} (起始: {start/1000}s, 时长: {len(segment)/1000}s)")
    
    return segments


def process_long_audio(input_file, tid="main"):
    """
    处理长音频文件（自动切分、顺序识别、合并结果）
    """
    # 切分音频
    segments = split_audio_file(input_file)
    
    all_results = []
    speaker_history = None
    
    for seg_idx, (seg_file, start_time) in enumerate(segments):
        print(f"\n{'='*50}")
        print(f"处理片段 {seg_idx+1}/{len(segments)}: {seg_file}")
        print(f"原始音频起始时间: {start_time}s")
        print(f"{'='*50}\n")
        
        # 创建识别任务，继承上一个片段的说话人状态
        t = TestSt(
            tid=tid,
            test_file=seg_file,
            segment_index=seg_idx,
            total_segments=len(segments),
            speaker_history=speaker_history
        )
        t.start()
        t.__th.join()  # 等待当前片段完成
        
        # 获取状态供下一个片段使用
        speaker_history = t.get_speaker_history()
        
        # 读取结果
        with open(t._TestSt__log_file, "r", encoding="utf-8") as f:
            content = f.read()
            all_results.append(f"\n=== 片段 {seg_idx} (原始时间: {start_time}s) ===\n{content}")
        
        # 清理临时文件
        if seg_file.startswith("temp_segment_"):
            os.remove(seg_file)
    
    # 合并所有结果
    merged_file = f"transcription_{tid}_merged.txt"
    with open(merged_file, "w", encoding="utf-8") as f:
        f.write(f"=== 完整转写结果: {input_file} ===\n")
        f.write("".join(all_results))
    
    print(f"\n✅ 全部处理完成！合并结果已保存到: {merged_file}")
    return merged_file


def multiruntest(num=1):
    """单文件测试（保持兼容）"""
    for i in range(0, num):
        name = "thread" + str(i)
        t = TestSt(name, "output_007.wav")
        t.start()

if __name__ == "__main__":
    nls.enableTrace(False)
    
    # ========== 使用方式 ==========
    
    # 方式1：处理长音频（自动切分）
    # process_long_audio("output_007.wav")
    
    # 方式2：保持原来的单文件测试
    multiruntest(1)