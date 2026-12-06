"""Google Drive 服務帳號整合：自動讀取自選股清單，並依月份上傳 PDF / Markdown / MP3。"""

from __future__ import annotations

import base64
import io
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

import requests
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

logger = logging.getLogger(__name__)

DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive"]
TICKER_PATTERN = re.compile(r"^[A-Z]{1,5}(?:[.-][A-Z]{1,2})?$")


def parse_watchlist_text(raw_text: str) -> list[str]:
    """從純文字、CSV 或 Google 文件內容中寬鬆擷取有效的美股代碼清單。"""
    tickers: list[str] = []
    seen: set[str] = set()

    for line in raw_text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        # 移除行尾註解
        line = line.split("#", 1)[0].strip()
        # 支援逗號、空白、全形逗號、分號、Tab 分隔
        tokens = re.split(r"[\s,，;；\t]+", line)
        for token in tokens:
            sym = token.strip().strip("\"'").upper()
            if not sym:
                continue
            if TICKER_PATTERN.match(sym) and sym not in seen:
                seen.add(sym)
                tickers.append(sym)
    return tickers


def load_local_watchlist(path: Path) -> list[str]:
    if not path.exists():
        return ["NVDA", "AAPL", "MSFT", "TSM", "VOO"]
    tickers = parse_watchlist_text(path.read_text(encoding="utf-8"))
    return tickers or ["NVDA", "AAPL", "MSFT", "TSM", "VOO"]


class GoogleDriveClient:
    """透過 Google Cloud Service Account 無人值守讀寫指定資料夾。"""

    def __init__(self, service_account_json: str, root_folder_id: str) -> None:
        self.root_folder_id = root_folder_id
        sa_info = self._load_credentials_dict(service_account_json)
        creds = service_account.Credentials.from_service_account_info(sa_info, scopes=DRIVE_SCOPES)
        self.service = build("drive", "v3", credentials=creds, cache_discovery=False)

    @staticmethod
    def _load_credentials_dict(raw_value: str) -> dict[str, Any]:
        candidate = raw_value.strip()
        if candidate.startswith("{"):
            return json.loads(candidate)
        p = Path(candidate)
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
        raise ValueError("GOOGLE_SERVICE_ACCOUNT_JSON 必須是合法的 JSON 字串或存在的 JSON 檔案路徑。")

    def fetch_watchlist(self, fallback_path: Path) -> list[str]:
        """優先從 Google Drive 讀取 watchlist（支援 Google 試算表、Google 文件與 .txt）。"""
        query = (
            f"'{self.root_folder_id}' in parents and trashed = false and "
            "(name = 'watchlist.txt' or name = 'watchlist' or name = '自選股' or name = '自選股.txt')"
        )
        try:
            resp = (
                self.service.files()
                .list(q=query, fields="files(id, name, mimeType)", pageSize=10)
                .execute()
            )
            files = resp.get("files", [])
            if not files:
                logger.info("Google Drive 資料夾中尚未找到自選股檔案，先使用專案預設 watchlist.txt。")
                return load_local_watchlist(fallback_path)

            target = files[0]
            file_id = target["id"]
            mime = target.get("mimeType", "")
            logger.info("從 Google Drive 讀取自選股清單：%s (%s)", target["name"], mime)

            buf = io.BytesIO()
            if mime == "application/vnd.google-apps.spreadsheet":
                request = self.service.files().export_media(fileId=file_id, mimeType="text/csv")
            elif mime == "application/vnd.google-apps.document":
                request = self.service.files().export_media(fileId=file_id, mimeType="text/plain")
            else:
                request = self.service.files().get_media(fileId=file_id)

            downloader = MediaIoBaseDownload(buf, request)
            done = False
            while not done:
                _, done = downloader.next_chunk()

            raw_text = buf.getvalue().decode("utf-8", errors="ignore")
            tickers = parse_watchlist_text(raw_text)
            if tickers:
                logger.info("成功讀取 Google Drive 自選股清單（共 %d 檔）: %s", len(tickers), ", ".join(tickers))
                return tickers

            logger.warning("Google Drive 自選股檔案內容未解析出有效美股代碼，改用預設清單。")
        except Exception as exc:
            logger.warning("讀取 Google Drive 自選股失敗 (%s)，改用本機 watchlist.txt。", exc)

        return load_local_watchlist(fallback_path)

    def _get_or_create_subfolder(self, parent_id: str, folder_name: str) -> str:
        safe_name = folder_name.replace("'", "\\'")
        query = (
            f"'{parent_id}' in parents and trashed = false and "
            f"mimeType = 'application/vnd.google-apps.folder' and name = '{safe_name}'"
        )
        resp = self.service.files().list(q=query, fields="files(id, name)", pageSize=5).execute()
        files = resp.get("files", [])
        if files:
            return files[0]["id"]

        metadata = {
            "name": folder_name,
            "mimeType": "application/vnd.google-apps.folder",
            "parents": [parent_id],
        }
        created = self.service.files().create(body=metadata, fields="id").execute()
        logger.info("已在 Google Drive 建立月份資料夾：%s", folder_name)
        return created["id"]

    def upload_or_update_file(self, folder_id: str, local_path: Path, mime_type: str) -> str:
        """上傳檔案至指定資料夾；若當日同名檔案已存在則直接更新覆蓋，不產生重複檔。"""
        safe_name = local_path.name.replace("'", "\\'")
        query = f"'{folder_id}' in parents and trashed = false and name = '{safe_name}'"
        resp = self.service.files().list(q=query, fields="files(id, name)", pageSize=5).execute()
        existing = resp.get("files", [])

        media = MediaFileUpload(str(local_path), mimetype=mime_type, resumable=True)
        if existing:
            file_id = existing[0]["id"]
            self.service.files().update(fileId=file_id, media_body=media).execute()
            logger.info("已更新 Google Drive 檔案：%s", local_path.name)
            return file_id

        metadata = {"name": local_path.name, "parents": [folder_id]}
        created = self.service.files().create(body=metadata, media_body=media, fields="id").execute()
        logger.info("已上傳至 Google Drive：%s", local_path.name)
        return created["id"]

    def _upload_via_apps_script(
        self,
        upload_url: str,
        secret: str,
        year_month: str,
        local_path: Path,
        mime_type: str,
    ) -> str:
        """透過使用者本人的 Google Apps Script 網頁應用程式上傳檔案（使用個人 5TB 空間配額）。"""
        b64_content = base64.b64encode(local_path.read_bytes()).decode("ascii")
        payload = {
            "secret": secret,
            "year_month": year_month,
            "filename": local_path.name,
            "mime_type": mime_type,
            "content_base64": b64_content,
        }
        resp = requests.post(upload_url, json=payload, timeout=180, allow_redirects=True)
        resp.raise_for_status()
        try:
            data = resp.json()
        except Exception as exc:
            snippet = resp.text[:300].replace("\n", " ")
            raise RuntimeError(f"Google Apps Script 回應非 JSON 格式（請確認部署權限為『所有人』）：{snippet}") from exc

        if not data.get("ok"):
            raise RuntimeError(f"Google Apps Script 上傳失敗：{data.get('error')}")
        file_id = str(data.get("fileId", ""))
        logger.info("已透過個人 Google Drive 通道上傳：%s (ID: %s)", local_path.name, file_id)
        return file_id

    def upload_daily_bundle(self, year_month: str, pdf_path: Path, md_path: Path, mp3_path: Path) -> None:
        """將當日 PDF、Markdown 與 MP3 上傳到 YYYY-MM 月份子資料夾。"""
        upload_url = os.getenv("GOOGLE_DRIVE_UPLOAD_URL", "").strip()
        if upload_url:
            secret = os.getenv("PODCAST_SECRET_PATH", "private-brief").strip().strip("/")
            logger.info("使用個人 Google Apps Script 通道上傳檔案至 Google Drive（%s）...", year_month)
            self._upload_via_apps_script(upload_url, secret, year_month, pdf_path, "application/pdf")
            self._upload_via_apps_script(upload_url, secret, year_month, md_path, "text/markdown")
            self._upload_via_apps_script(upload_url, secret, year_month, mp3_path, "audio/mpeg")
            return

        month_folder_id = self._get_or_create_subfolder(self.root_folder_id, year_month)
        self.upload_or_update_file(month_folder_id, pdf_path, "application/pdf")
        self.upload_or_update_file(month_folder_id, md_path, "text/markdown")
        self.upload_or_update_file(month_folder_id, mp3_path, "audio/mpeg")
