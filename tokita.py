import os
import time
import requests
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
import pickle
from requests.exceptions import SSLError

# GoogleフォトAPIのスコープ
SCOPES = [
    'https://www.googleapis.com/auth/photoslibrary.appendonly',
    'https://www.googleapis.com/auth/photoslibrary.readonly',
    'https://www.googleapis.com/auth/photoslibrary.sharing'
]

# フォルダ監視対象
WATCH_FOLDER = r"C:\tokita"

# ★ここに有効なアルバムIDを固定で設定（create_albumで取得したもの）
ALBUM_ID = "AKIE58yfnQ7zJQpo28fknck5-XWM0mDbL_v7OKTfMg10N4FRm2ivi8i9_Q0r-NeweIjya_WOgBBc"
# ログ出力関数
def log(message):
    with open("log.txt", "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")

# 認証処理
def get_credentials():
    log("認証処理開始")
    creds = None
    try:
        token_path = os.path.join("C:\\tokita\\tokita", "token.pickle")
        cred_path = os.path.join("C:\\tokita\\tokita", "credentials.json")

        if os.path.exists(token_path):
            log("token.pickle を読み込み中")
            with open(token_path, 'rb') as token:
                creds = pickle.load(token)

        if not creds or not creds.valid:
            log("認証が必要です")
            if creds and creds.expired and creds.refresh_token:
                log("トークンをリフレッシュ中")
                creds.refresh(Request())
            else:
                log("ブラウザ認証を開始します")
                flow = InstalledAppFlow.from_client_secrets_file(cred_path, SCOPES)
                creds = flow.run_local_server(port=0)
            with open(token_path, 'wb') as token:
                pickle.dump(creds, token)
            log("認証完了、トークン保存済み")
        else:
            log("既存トークンで認証済み")
    except Exception as e:
        log("認証処理中に例外発生: " + str(e))
    return creds

# 書き込み完了を待つ
def wait_for_complete(file_path, timeout=30):
    prev_size = -1
    for _ in range(timeout * 2):  # 最大30秒待機
        try:
            curr_size = os.path.getsize(file_path)
            if curr_size == prev_size and curr_size > 0:
                return True
            prev_size = curr_size
        except FileNotFoundError:
            pass
        time.sleep(0.5)
    return False

# SSLリトライ付きPOST
def safe_post(url, data, headers, retries=3):
    for i in range(retries):
        try:
            return requests.post(url, data=data, headers=headers).text
        except SSLError as e:
            log(f"[SSLエラー] {i+1}回目: {e}")
            time.sleep(2)
    log("SSLエラーが解消されませんでした")
    return None

# Googleフォトにアップロード
def upload_photo(file_path, creds, album_id):
    # トークンが期限切れなら更新
    if creds and creds.expired and creds.refresh_token:
        log("アクセストークンを更新中...")
        creds.refresh(Request())

    headers = {"Authorization": "Bearer " + creds.token}
    upload_url = "https://photoslibrary.googleapis.com/v1/uploads"

    for i in range(10):
        if os.path.exists(file_path):
            break
        time.sleep(0.5)
    else:
        log("ファイルが見つかりませんでした: " + file_path)
        return

    with open(file_path, 'rb') as f:
        img_bytes = f.read()

    upload_token = safe_post(upload_url, img_bytes, headers={
        "Authorization": "Bearer " + creds.token,
        "Content-type": "application/octet-stream",
        "X-Goog-Upload-File-Name": os.path.basename(file_path),
        "X-Goog-Upload-Protocol": "raw",
    })

    if not upload_token:
        log("アップロードトークンの取得に失敗しました: " + file_path)
        return

    create_url = "https://photoslibrary.googleapis.com/v1/mediaItems:batchCreate"
    body = {
        "albumId": album_id,
        "newMediaItems": [{
            "description": "Uploaded by script",
            "simpleMediaItem": {"uploadToken": upload_token}
        }]
    }
    try:
        response = requests.post(create_url, headers=headers, json=body)
        log("Uploaded: " + file_path + " → " + str(response.json()))
    except Exception as e:
        log("アルバム追加時にエラー: " + str(e))

# フォルダ監視イベント
class PhotoHandler(FileSystemEventHandler):
    def __init__(self, creds, album_id):
        self.creds = creds
        self.album_id = album_id

    def on_created(self, event):
        if not event.is_directory and not event.src_path.endswith(".crdownload"):
            log("New file detected: " + event.src_path)
            if wait_for_complete(event.src_path):
                upload_photo(event.src_path, self.creds, self.album_id)
            else:
                log("ファイルの書き込みが完了しませんでした: " + event.src_path)

# メイン処理
if __name__ == "__main__":
    os.chdir("C:\\tokita\\tokita")  # 認証ファイルのある場所に移動
    log("スクリプト起動中...")
    creds = get_credentials()
    log("認証完了")
    event_handler = PhotoHandler(creds, ALBUM_ID)
    observer = Observer()
    observer.schedule(event_handler, WATCH_FOLDER, recursive=False)
    log("フォルダ監視設定完了")
    observer.start()
    log("フォルダ監視開始: " + WATCH_FOLDER)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()