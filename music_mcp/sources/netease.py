
"""网易云音乐音源（开源社区常用接口方案）。"""

from __future__ import annotations

import logging
from typing import List

import httpx

from music_mcp.config import settings
from music_mcp.models import PlayResult, Song
from music_mcp.utils import clean_text

from .base import MusicSource, SourceError

logger = logging.getLogger("music_mcp.sources.netease")


class NeteaseSource(MusicSource):
    name = "netease"
    display_name = "网易云音乐"

    SEARCH_URL = "https://music.163.com/api/search/get/web"

    def __init__(self) -> None:
        self._client = httpx.AsyncClient(
            timeout=settings.source_timeout,
            follow_redirects=False,
            proxy=settings.http_proxy,
            headers={
                "User-Agent": settings.user_agent,
                "Referer": "https://music.163.com/",
                "Accept": "application/json, text/plain, */*",
            },
        )

    async def search(self, query: str, limit: int = 10) -> List[Song]:
        params = {
            "csrf_token": "",
            "s": query,
            "type": "1",
            "offset": "0",
            "limit": str(limit),
        }

        try:
            resp = await self._client.get(
                self.SEARCH_URL,
                params=params
            )
            resp.raise_for_status()
            data = resp.json()

        except Exception as exc:
            raise SourceError(
                f"网易云搜索失败: {exc}"
            ) from exc

        # Проверяем формат ответа API
        if not isinstance(data, dict):
            raise SourceError(
                "网易云搜索返回的数据格式异常"
            )

        if data.get("code") not in (200, None):
            raise SourceError(
                f"网易云搜索返回异常 code={data.get('code')}"
            )

        result = data.get("result") or {}

        if not isinstance(result, dict):
            return []

        songs_data = result.get("songs") or []

        if not isinstance(songs_data, list):
            return []

        songs: List[Song] = []

        for item in songs_data:

            # Пропускаем некорректные записи
            if not isinstance(item, dict):
                continue

            sid = str(item.get("id", ""))
            title = clean_text(
                str(item.get("name", "")).strip()
            )

            if not sid or not title:
                continue

            # Обработка исполнителей
            artists = item.get("artists") or item.get("ar") or []

            artist_names = []

            if isinstance(artists, list):
                for a in artists:

                    if isinstance(a, dict):
                        name = a.get("name", "")

                    elif isinstance(a, str):
                        name = a

                    else:
                        name = ""

                    if name:
                        artist_names.append(
                            clean_text(str(name))
                        )

            elif isinstance(artists, str):
                artist_names.append(
                    clean_text(artists)
                )

            artist = (
                " / ".join(artist_names)
                or "未知歌手"
            )

            # Обработка альбома
            album_info = item.get("album") or {}

            if isinstance(album_info, dict):
                album = clean_text(
                    str(album_info.get("name", "") or "")
                )

                cover_url = clean_text(
                    str(
                        album_info.get("picUrl", "")
                        or item.get("picUrl", "")
                        or ""
                    )
                )

            else:
                album = ""

                cover_url = clean_text(
                    str(item.get("picUrl", "") or "")
                )

            # Длительность песни
            try:
                duration = (
                    int(item.get("duration", 0) or 0)
                    // 1000
                )
            except (TypeError, ValueError):
                duration = 0

            # Добавляем песню в результат
            songs.append(
                Song(
                    source=self.name,
                    source_name=self.display_name,
                    song_id=sid,
                    title=title,
                    artist=artist,
                    album=album,
                    duration=duration,
                    cover_url=cover_url,
                )
            )

        return songs

    async def get_play_url(self, song: Song) -> PlayResult:
        """外链方式获取 128k mp3；不走复杂 eapi 加密。"""

        outer_url = (
            f"https://music.163.com/song/media/outer/url"
            f"?id={song.song_id}.mp3"
        )

        try:
            resp = await self._client.get(outer_url)

        except Exception as exc:
            raise SourceError(
                f"网易云解析播放地址失败: {exc}"
            ) from exc

        if resp.status_code in (301, 302, 303, 307, 308):
            location = (
                resp.headers.get("location")
                or resp.headers.get("Location")
            )

            if location:
                return PlayResult(
                    url=location,
                    mime_type="audio/mpeg",
                    note="网易云外链"
                )

        if resp.status_code == 200 and resp.content:
            return PlayResult(
                url=outer_url,
                mime_type="audio/mpeg",
                note="网易云外链"
            )

        raise SourceError(
            "网易云该歌曲不可用（可能为 VIP/下架）"
        )
