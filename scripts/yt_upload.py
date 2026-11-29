"""엇이야기 유튜브 업로더 (GitHub Actions에서만 실행)

드라이브에 있는 완성본 영상을 받아 유튜브에 올린다.
열쇠(YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN)는 GitHub 비밀 저장소에서만 읽는다.
"""
import io
import json
import os
import sys

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/drive.readonly",
]


def creds() -> Credentials:
    c = Credentials(
        token=None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token",
        scopes=SCOPES,
    )
    return c


def download(drive, file_id: str, path: str) -> None:
    meta = drive.files().get(fileId=file_id, fields="name,size,mimeType", supportsAllDrives=True).execute()
    print(f"드라이브 파일: {meta.get('name')} ({int(meta.get('size', 0)) // 1024 // 1024}MB, {meta.get('mimeType')})")
    req = drive.files().get_media(fileId=file_id, supportsAllDrives=True)
    with io.FileIO(path, "wb") as fh:
        dl = MediaIoBaseDownload(fh, req, chunksize=8 * 1024 * 1024)
        done = False
        while not done:
            status, done = dl.next_chunk()
            if status:
                print(f"받는 중 {int(status.progress() * 100)}%")


def upload(yt, path: str, title: str, description: str, tags: list[str], privacy: str) -> str:
    status = {
        "privacyStatus": privacy,
        "selfDeclaredMadeForKids": False,  # 아동용 아님(회사 규칙: 성인 대상 각색)
        "containsSyntheticMedia": True,  # AI 사용 표시(확인 필요: API가 거부하면 아래에서 빼고 다시 시도)
    }
    body = {
        "snippet": {"title": title, "description": description, "tags": tags, "categoryId": "1", "defaultLanguage": "ko"},
        "status": status,
    }

    def _insert(b):
        media = MediaFileUpload(path, mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
        req = yt.videos().insert(part="snippet,status", body=b, media_body=media)
        resp = None
        while resp is None:
            st, resp = req.next_chunk()
            if st:
                print(f"올리는 중 {int(st.progress() * 100)}%")
        return resp

    try:
        resp = _insert(body)
    except HttpError as e:
        if "containsSyntheticMedia" in str(e):
            print("AI 사용 표시 항목을 API가 받지 않아 빼고 다시 올립니다. YouTube Studio에서 직접 체크해야 합니다.")
            body["status"].pop("containsSyntheticMedia")
            resp = _insert(body)
        else:
            raise
    vid = resp["id"]
    print(f"완료: https://youtube.com/shorts/{vid}")
    print("상태:", json.dumps(resp.get("status", {}), ensure_ascii=False))
    return vid


def main() -> None:
    file_id = os.environ["DRIVE_FILE_ID"]
    title = os.environ["VIDEO_TITLE"]
    description = os.environ.get("VIDEO_DESCRIPTION", "").replace("\\n", "\n")
    tags = [t.strip() for t in os.environ.get("VIDEO_TAGS", "").split(",") if t.strip()]
    privacy = os.environ.get("VIDEO_PRIVACY", "private")
    if privacy not in ("private", "unlisted", "public"):
        sys.exit("공개 범위는 private, unlisted, public 중 하나여야 합니다.")
    c = creds()
    drive = build("drive", "v3", credentials=c, cache_discovery=False)
    yt = build("youtube", "v3", credentials=c, cache_discovery=False)
    path = "video.mp4"
    download(drive, file_id, path)
    vid = upload(yt, path, title, description, tags, privacy)
    with open(os.environ.get("GITHUB_STEP_SUMMARY", os.devnull), "a", encoding="utf-8") as s:
        s.write(f"## 업로드 완료\n- 제목: {title}\n- 공개 범위: {privacy}\n- 링크: https://youtube.com/shorts/{vid}\n")


if __name__ == "__main__":
    main()
