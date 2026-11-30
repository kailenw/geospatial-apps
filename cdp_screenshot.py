#!/usr/bin/env python3
"""
Lightweight headless Chrome DevTools Protocol (CDP) screenshot utility.
Zero external dependencies (uses Python standard library socket, json, base64).
"""

import sys
import socket
import json
import base64
import os
import time
import urllib.request

class SimpleWebSocket:
    def __init__(self, host, port, path):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.connect((host, port))
        
        key = base64.b64encode(os.urandom(16)).decode('utf-8')
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode('utf-8'))
        
        resp = b""
        while b"\r\n\r\n" not in resp:
            resp += self.sock.recv(4096)

    def send(self, data):
        payload = data.encode('utf-8') if isinstance(data, str) else data
        length = len(payload)
        header = bytearray([0x81])
        
        mask = os.urandom(4)
        if length <= 125:
            header.append(0x80 | length)
        elif length <= 65535:
            header.append(0x80 | 126)
            header.extend(length.to_bytes(2, 'big'))
        else:
            header.append(0x80 | 127)
            header.extend(length.to_bytes(8, 'big'))
        
        header.extend(mask)
        masked = bytearray(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(header + masked)

    def recv(self):
        head = self.sock.recv(2)
        if len(head) < 2:
            return None
        length = head[1] & 0x7F
        if length == 126:
            length = int.from_bytes(self.sock.recv(2), 'big')
        elif length == 127:
            length = int.from_bytes(self.sock.recv(8), 'big')
        
        data = bytearray()
        while len(data) < length:
            chunk = self.sock.recv(min(4096, length - len(data)))
            if not chunk:
                break
            data.extend(chunk)
        return data.decode('utf-8', errors='ignore')

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass

def capture_screenshot(port=9222, output_path="screenshot.png", target_url="map.html", delay=2.0):
    time.sleep(delay)
    tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read().decode())
    target = next((t for t in tabs if target_url in t.get("url", "")), None)
    if not target:
        raise RuntimeError(f"Target page containing '{target_url}' not found in Chrome tabs.")
    
    ws_url = target["webSocketDebuggerUrl"]
    parts = ws_url.replace("ws://", "").split("/", 1)
    host, p = parts[0].split(":")
    path = "/" + parts[1]
    
    ws = SimpleWebSocket(host, int(p), path)
    ws.send(json.dumps({"id": 1, "method": "Runtime.enable"}))
    ws.send(json.dumps({"id": 2, "method": "Page.enable"}))
    time.sleep(1.5)
    
    ws.send(json.dumps({"id": 5, "method": "Page.captureScreenshot", "params": {"format": "png"}}))
    ws.sock.settimeout(8.0)
    
    screenshot_data = None
    for _ in range(30):
        try:
            msg = ws.recv()
            if not msg:
                break
            parsed = json.loads(msg)
            if parsed.get("id") == 5:
                screenshot_data = parsed.get("result", {}).get("data")
                break
        except Exception:
            break
            
    ws.close()
    
    if screenshot_data:
        raw_bytes = base64.b64decode(screenshot_data)
        with open(output_path, "wb") as f:
            f.write(raw_bytes)
        print(f"Captured {len(raw_bytes):,} bytes to {output_path}")
        return True
    else:
        print("Failed to capture screenshot data.")
        return False

if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9222
    out = sys.argv[2] if len(sys.argv) > 2 else "map_screenshot.png"
    capture_screenshot(port=port, output_path=out)
