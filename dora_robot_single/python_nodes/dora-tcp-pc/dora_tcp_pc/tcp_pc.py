import os  
import socket
import struct
import pickle
import logging
import numpy as np
import pyarrow as pa
from dora import Node

class TCPReceiver:
    def __init__(self, port):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(('0.0.0.0', port))
        self.sock.listen(1)
        logging.info(f"Listening on port {port}")

    def _recv_exact(self, conn, size):
        data = bytearray()
        while len(data) < size:
            packet = conn.recv(size - len(data))
            if not packet:
                raise ConnectionError("Connection closed")
            data.extend(packet)
        return bytes(data)

    def _unpack(self, conn):
        try:
            # 一次性读取16字节协议头（4B魔数 + 4B元数据长度 + 8B数据长度）
            header = self._recv_exact(conn, 16)
            magic, meta_len, data_len = struct.unpack('!IIQ', header)
            
            # logging.info(f"收到包头: magic={hex(magic)} meta_len={meta_len}B data_len={data_len}B")
            
            # 读取元数据
            meta_bytes = self._recv_exact(conn, meta_len)
            metadata = pickle.loads(meta_bytes)
            logging.debug(f"元数据解析: {metadata.keys()}")
            
            # 读取数据体
            data_bytes = self._recv_exact(conn, data_len)
            # logging.info(f"收到数据包: 总大小 {len(header)+len(meta_bytes)+len(data_bytes)}B")
            
            # 重建numpy数组（与Gemini335节点完全一致）
            if 'encoding' in metadata:  # image_depth数据
                arr = np.frombuffer(data_bytes, dtype=np.uint8).reshape(
                    metadata['height'], 
                    metadata['width'],
                    3  # RGB通道
                )
            else:  # depth数据
                arr = np.frombuffer(data_bytes, dtype=np.float64).reshape(
                    metadata['height'],
                    metadata['width']
                )
                
            return pa.array(arr.ravel()), metadata
        except struct.error as e:
            logging.error(f"协议解析错误: {e}")
            raise

def main():
    logging.basicConfig(level=logging.INFO)
    node = Node()
    # 修复后的环境变量读取
    receiver = TCPReceiver(int(os.getenv("TCP_LISTEN_PORT", "5002"))) 
    
    conn, addr = receiver.sock.accept()
    logging.info(f"Connected by {addr}")
    
    try:
        while True:
            data, metadata = receiver._unpack(conn)
            event_id = "image_depth" if 'encoding' in metadata else "depth"
            node.send_output(event_id, data, metadata)
            logging.info(f"Forwarded {event_id} to Dora")
    finally:
        conn.close()