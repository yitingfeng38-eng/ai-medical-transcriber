import base64
import hashlib
import hmac
import json
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlencode
import requests
import os

# 从环境变量中获取讯飞的密钥，这样更安全
APPID = os.environ.get('XF_APPID')
APIKey = os.environ.get('XF_APIKEY')
APISecret = os.environ.get('XF_APISECRET')

# 讯飞的API地址
HOST = 'https://raasr.xfyun.cn/api'

class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        content_length = int(self.headers['Content-Length'])
        file_content = self.rfile.read(content_length)

        if not all([APPID, APIKey, APISecret]):
            self.send_response(500)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({'error': 'XFyun credentials not configured in environment variables.'}).encode('utf-8'))
            return

        task_id = self.prepare_task(file_content)
        if not task_id:
            self.send_response(500)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({'error': 'Failed to create transcription task.'}).encode('utf-8'))
            return

        # 轮询查询结果
        for i in range(10): # 最多轮询10次，每次间隔3秒
            time.sleep(3)
            result = self.get_result(task_id)
            if result:
                self.send_response(200)
                self.send_header('Content-type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({'transcribed_text': result}).encode('utf-8'))
                return
        
        self.send_response(500)
        self.send_header('Content-type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps({'error': 'Transcription task timed out.'}).encode('utf-8'))

    def get_signature(self, ts):
        tmp_sha = hmac.new(APISecret.encode('utf-8'), (APPID + ts).encode('utf-8'), hashlib.sha1).digest()
        signature = base64.b64encode(tmp_sha).decode('utf-8')
        return signature

    def prepare_task(self, file_data):
        ts = str(int(time.time()))
        signature = self.get_signature(ts)
        
        prepare_url = HOST + '/prepare'
        
        headers = {'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8'}
        
        body = {
            'app_id': APPID,
            'ts': ts,
            'signa': signature,
            'file_len': str(len(file_data)),
            'file_name': 'uploaded_audio.mp3', # 文件名可以固定
            'slice_num': '1'
        }

        try:
            response = requests.post(prepare_url, data=body, headers=headers)
            response.raise_for_status()
            resp_data = response.json()
            if resp_data.get('ok') == 0:
                task_id = resp_data.get('data')
                upload_url = HOST + '/upload'
                upload_body = {'task_id': task_id, 'upload_file_path': 'uploaded_audio.mp3'}
                
                # 上传文件
                files = {'file': ('uploaded_audio.mp3', file_data, 'audio/mpeg')}
                upload_response = requests.post(upload_url, data=upload_body, files=files)
                upload_response.raise_for_status()

                # 合并文件
                merge_url = HOST + '/merge'
                merge_body = {'app_id': APPID, 'ts': str(int(time.time())), 'signa': self.get_signature(str(int(time.time()))), 'task_id': task_id}
                merge_response = requests.post(merge_url, data=merge_body, headers=headers)
                merge_response.raise_for_status()
                return task_id
        except requests.exceptions.RequestException as e:
            print(f"Error preparing task: {e}")
            return None
        return None

    def get_result(self, task_id):
        ts = str(int(time.time()))
        signature = self.get_signature(ts)
        
        result_url = HOST + '/getResult'
        body = {'app_id': APPID, 'ts': ts, 'signa': signature, 'task_id': task_id}
        
        try:
            response = requests.post(result_url, data=body)
            response.raise_for_status()
            resp_data = response.json()
            # 如果任务还在处理中，会返回特定的状态码
            if resp_data.get('err_no') == 26605:
                return None # 任务还在进行中
            
            if resp_data.get('ok') == 0 and resp_data.get('data'):
                data_str = resp_data.get('data')
                # 讯飞返回的结果是带转义的JSON字符串，需要解析
                result_list = json.loads(data_str)
                full_text = "".join([item['onebest'] for item in result_list])
                return full_text
        except requests.exceptions.RequestException as e:
            print(f"Error getting result: {e}")
            return None
        return None
