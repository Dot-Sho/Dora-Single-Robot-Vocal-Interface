"""Dora麦克风节点 - NVIDIA THOR平台优化版本."""

import os
import time as tm
import numpy as np
import pyarrow as pa
import subprocess
import signal
import sys
from dora import Node

MAX_DURATION = float(os.getenv("MAX_DURATION", "0.4"))
SAMPLE_RATE = int(os.getenv("SAMPLE_RATE", "16000"))


class MicrophoneNode:
    """麦克风节点类，专门为NVIDIA THOR平台设计."""
    
    def __init__(self):
        self.node = Node()
        self.process = None
        self.finished = False
        
        # 设置信号处理器，确保正确清理
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
    
    def _signal_handler(self, signum, frame):
        """信号处理器，确保正确清理资源."""
        print(f"收到信号 {signum}，正在清理资源...")
        self.finished = True
        if self.process:
            self.process.terminate()
        sys.exit(0)
    
    def record_with_pw_record(self):
        """使用pw-record录音，专门为PipeWire优化."""
        print("启动PipeWire录音...")
        
        # 检查是否有Dora事件
        always_none = self.node.next(timeout=0.001) is None
        
        # pw-record命令
        cmd = [
            'pw-record',
            '--format', 's16',
            '--rate', str(SAMPLE_RATE),
            '--channels', '1',
            '-'  # 输出到stdout
        ]
        
        try:
            print(f"启动命令: {' '.join(cmd)}")
            self.process = subprocess.Popen(
                cmd, 
                stdout=subprocess.PIPE, 
                stderr=subprocess.PIPE,
                bufsize=0  # 无缓冲
            )
            
            chunk_size = int(SAMPLE_RATE * MAX_DURATION * 2)  # 2 bytes per sample
            audio_count = 0
            
            while not self.finished:
                # 检查进程状态
                if self.process.poll() is not None:
                    print(f"pw-record进程退出，返回码: {self.process.returncode}")
                    stderr_output = self.process.stderr.read().decode('utf-8', errors='ignore')
                    if stderr_output:
                        print(f"pw-record错误输出: {stderr_output}")
                    break
                
                # 读取音频数据
                try:
                    data = self.process.stdout.read(chunk_size)
                    
                    if data and len(data) > 0:
                        # 转换为numpy数组
                        audio_data = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
                        
                        # 发送音频数据
                        self.node.send_output("audio", pa.array(audio_data))
                        
                        audio_count += 1
                        # 每10次打印一次，减少日志量
                        if audio_count % 10 == 0:
                            print(f"已发送 {audio_count} 个音频块，当前长度: {len(audio_data)}")
                    
                    # 检查Dora事件 - 按照原始Orin代码的逻辑
                    if not always_none:
                        event = self.node.next(timeout=0.001)
                        # 如果always_none为False但event为None，说明dataflow结束了
                        self.finished = event is None
                            
                except Exception as e:
                    print(f"读取音频数据时出错: {e}")
                    break
                    
        except Exception as e:
            print(f"pw-record启动失败: {e}")
            raise
        finally:
            if self.process:
                print("正在终止pw-record进程...")
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    print("强制杀死pw-record进程...")
                    self.process.kill()
    
    def try_sounddevice_fallback(self):
        """尝试sounddevice作为备用方案."""
        try:
            import sounddevice as sd
            print("尝试sounddevice备用方案...")
            
            # 查找可用设备
            devices = sd.query_devices()
            input_device = None
            
            # 查找默认输入设备
            for idx, device in enumerate(devices):
                if device['max_input_channels'] > 0:
                    input_device = idx
                    print(f"找到输入设备: {idx} - {device['name']}")
                    break
            
            if input_device is None:
                print("未找到可用的输入设备")
                return False
            
            # 尝试录音
            buffer = []
            start_time = tm.time()
            always_none = self.node.next(timeout=0.001) is None
            
            def callback(indata, frames, time, status):
                nonlocal buffer, start_time
                
                if status:
                    print(f"音频状态: {status}")
                
                current_time = tm.time()
                if current_time - start_time > MAX_DURATION:
                    if buffer:
                        audio_data = np.array(buffer).ravel().astype(np.float32) / 32768.0
                        self.node.send_output("audio", pa.array(audio_data))
                        print(f"sounddevice发送音频数据，长度: {len(audio_data)}")
                    
                    if not always_none:
                        event = self.node.next(timeout=0.001)
                        # 如果always_none为False但event为None，说明dataflow结束了
                        self.finished = event is None
                    
                    buffer = []
                    start_time = current_time
                else:
                    if len(indata.shape) > 1:
                        buffer.extend(indata[:, 0])
                    else:
                        buffer.extend(indata)
            
            with sd.InputStream(
                callback=callback,
                dtype=np.int16,
                channels=1,
                samplerate=SAMPLE_RATE,
                device=input_device,
                blocksize=1024
            ):
                print("sounddevice录音开始...")
                while not self.finished:
                    sd.sleep(1000)
            
            return True
            
        except Exception as e:
            print(f"sounddevice备用方案失败: {e}")
            return False
    
    def run(self):
        """运行麦克风节点."""
        print("初始化NVIDIA THOR麦克风节点...")
        print("检测到PipeWire音频系统")
        
        # 首先尝试pw-record
        try:
            self.record_with_pw_record()
            print("pw-record录音正常结束")
        except Exception as e:
            print(f"pw-record失败: {e}")
            print("尝试sounddevice备用方案...")
            
            if not self.try_sounddevice_fallback():
                print("所有录音方案都失败了")
                return False
        
        return True


def main():
    """主函数."""
    mic_node = MicrophoneNode()
    mic_node.run()


if __name__ == "__main__":
    main()