import unittest
import http.client
import json
import base64

class TestLLM(unittest.TestCase):
    def local_img_to_base64(self, img_path):
        with open(img_path, "rb") as f:
            img_bytes = f.read()
        b64_str = base64.b64encode(img_bytes).decode("utf-8")
        return f"data:image/png;base64,{b64_str}"

    def test_image_chat(self):
        local_image_path = "test_picture.png"
        img_base64 = self.local_img_to_base64(local_image_path)

        conn = http.client.HTTPSConnection("api.tu-zi.com")
        payload = json.dumps({
            "model": "gpt-5.4",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "这张图片里有什么？"},
                        {
                            "type": "image_url",
                            "image_url": {"url": img_base64, "detail": "auto"}
                        }
                    ]
                }
            ]
        })
        headers = {
            'Authorization': 'Bearer sk-xqNjMY82mr4zohhVxSJJ0UbhJvjhClck4Fe5yjJEmWoIYgb6',
            'Content-Type': 'application/json'
        }

        conn.request("POST", "/v1/chat/completions", payload, headers)
        res = conn.getresponse()
        data = res.read()
        print("状态码:", res.status)
        print("返回:", data.decode("utf-8"))
        conn.close()

if __name__ == "__main__":
    unittest.main()