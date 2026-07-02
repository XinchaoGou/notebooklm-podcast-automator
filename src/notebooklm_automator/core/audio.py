"""Audio generation and retrieval operations for NotebookLM Automator."""

import logging
import time
from typing import Any, Callable, Dict, Optional, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import Page

logger = logging.getLogger(__name__)


class AudioManager:
    """Manages audio generation and retrieval for a NotebookLM page."""

    def __init__(self, page: "Page", get_text: Callable[[str], str]):
        self.page = page
        self._get_text = get_text

    def generate(
        self,
        style: Optional[str] = None,
        prompt: Optional[str] = None,
        language: Optional[str] = None,
    ) -> str:
        """Generate an audio overview and return a job ID."""
        edit_icon = self.page.locator(
            "mat-icon:has-text('chevron_forward'), "
            "mat-icon.edit-button-icon, "
            "mat-icon:has-text('edit')"
        ).first
        if not edit_icon.is_visible():
            edit_btn = self.page.locator(
                "button:has(mat-icon.edit-button-icon), "
                "button:has(mat-icon:has-text('chevron_forward')), "
                "button:has(mat-icon:has-text('edit'))"
            ).first
            if edit_btn.is_visible():
                edit_btn.click()
            else:
                raise RuntimeError(
                    "Could not find Edit/Customize icon for Audio Overview"
                )
        else:
            edit_icon.click(force=True)

        self.page.wait_for_selector("mat-dialog-container", state="visible")

        if style:
            style_text = self._get_text(f"{style}_radio_button")
            style_button = self.page.locator(
                f"mat-radio-button:has-text('{style_text}')"
            )
            if style_button.count() > 0 and style_button.is_visible():
                style_button.click()
            else:
                raise RuntimeError(
                    f"Could not find {style} radio button for Audio Overview"
                )

        if language:
            select_trigger = self.page.locator("mat-select").first
            if select_trigger.is_visible():
                select_trigger.click()
                self.page.wait_for_selector("mat-option", state="visible")

                option = self.page.locator(
                    f"mat-option:has-text('{language}')")
                if option.is_visible():
                    option.click()
                else:
                    self.page.keyboard.press("Escape")

        if prompt:
            placeholder_snippet = self._get_text("prompt_textarea_placeholder")
            textarea = self.page.locator(
                f"textarea[placeholder*='{placeholder_snippet}']"
            )

            if not textarea.is_visible():
                textarea = self.page.locator(
                    "mat-dialog-container textarea").last

            if textarea.is_visible():
                textarea.fill(prompt)

        generate_btn = self.page.locator(
            f"mat-dialog-actions button:has-text('{self._get_text('generate_button')}')"
        ).last
        if not generate_btn.is_visible():
            generate_btn = self.page.locator("mat-dialog-actions button").last

        generate_btn.click()

        try:
            self.page.wait_for_selector(
                "mat-dialog-container", state="hidden", timeout=5000
            )
        except Exception:
            pass

        time.sleep(2)

        items = self.page.locator(".artifact-library-container")
        count = items.count()

        return str(count)

    def _download_dir(self) -> str:
        import os

        return os.environ.get("DOWNLOAD_DIR", "/app/downloads")

    def _reset_download_behavior(self):
        """Reset Chrome's download behavior to normal."""
        try:
            # Remove any active route handlers
            self.page.unroute("**/*")
        except Exception:
            pass

        try:
            # Reset download behavior via CDP
            cdp = self.page.context.new_cdp_session(self.page)
            cdp.send("Page.setDownloadBehavior", {
                "behavior": "allow",
                "downloadPath": self._download_dir(),
            })
        except Exception:
            pass

    def get_status(self, job_id: str) -> Dict[str, str]:
        """Check the status of an audio generation job."""
        try:
            index = int(job_id) - 1
        except ValueError:
            return {"status": "unknown", "error": "Invalid job_id format"}

        parent = self.page.locator("artifact-library")
        children = parent.locator(":scope > *")
        count = children.count()

        if count <= index:
            return {"status": "unknown", "error": "Job ID not found"}

        item = children.nth(index)
        text_content = item.inner_text()

        generating_text = self._get_text("generating_status_text")
        if "sync" in text_content or generating_text in text_content:
            return {"status": "generating"}

        if "play_arrow" in text_content or item.locator(
            "mat-icon:has-text('play_arrow')"
        ).is_visible():
            return {"status": "completed"}

        error_text = self._get_text("error_text")
        if "error" in text_content.lower() or error_text in text_content.lower():
            return {"status": "failed"}

        return {"status": "unknown"}

    def _close_audio_player_if_open(self) -> None:
        """Close the audio player overlay if it is open."""
        try:
            close_player_button = self.page.locator(
                f"button[aria-label='{self._get_text('close_audio_player_button')}']"
            )
            if close_player_button.count() > 0 and close_player_button.first.is_visible():
                close_player_button.first.click()
                self.page.wait_for_timeout(300)
        except Exception:
            pass

    def _wait_for_download_file(
        self,
        download_dir: str,
        before_files: set,
        timeout: int = 120,
    ) -> Optional[str]:
        """Poll the download directory until a new completed file appears."""
        import os

        deadline = time.time() + timeout
        while time.time() < deadline:
            for name in os.listdir(download_dir):
                if name in before_files or name.startswith("."):
                    continue
                if name.endswith(".crdownload"):
                    continue
                path = os.path.join(download_dir, name)
                if not os.path.isfile(path):
                    continue
                size_a = os.path.getsize(path)
                self.page.wait_for_timeout(500)
                size_b = os.path.getsize(path)
                if size_a == size_b and size_b > 0:
                    return path
            self.page.wait_for_timeout(500)
        return None

    def get_download_url(self, job_id: str) -> Optional[str]:
        """Get the direct file URL for generated audio."""
        self._close_audio_player_if_open()
        try:
            index = int(job_id) - 1
        except ValueError:
            logger.error("Invalid job_id format: %s", job_id)
            return None

        parent = self.page.locator("artifact-library")
        items = parent.locator(":scope > *")
        count = items.count()

        if index < 0 or index >= count:
            logger.error("Job ID %s not found (items=%s)", job_id, count)
            return None

        item = items.nth(index)
        try:
            item.scroll_into_view_if_needed(timeout=2000)
        except Exception:
            pass

        play_btn = item.locator(
            f"button[aria-label='{self._get_text('play_arrow_button')}']"
        ).first

        if not play_btn.is_visible():
            logger.error("Play button not found for job %s", job_id)
            return None

        try:
            play_btn.wait_for(state="visible", timeout=1000)
        except Exception:
            pass

        captured_url: Dict[str, Optional[str]] = {"value": None}

        def route_handler(route, request):
            try:
                url = request.url
                if captured_url["value"] is None and (
                    request.resource_type == "media"
                    or "googleusercontent.com/notebooklm" in url
                ):
                    captured_url["value"] = url
                    route.abort("blockedbyclient")
                    return
            except Exception:
                pass

            try:
                route.continue_()
            except Exception:
                pass

        pattern = "**/*"

        try:
            self.page.route(pattern, route_handler)

            try:
                play_btn.click()
            except Exception as click_error:
                logger.error(
                    "Failed to click play for job %s: %s", job_id, click_error
                )
                return None

            timeout_seconds = 30
            start_time = time.time()
            while (
                captured_url["value"] is None
                and (time.time() - start_time) < timeout_seconds
            ):
                self.page.wait_for_timeout(100)
        finally:
            try:
                self.page.unroute(pattern, route_handler)
            except Exception:
                pass

        try:
            if captured_url["value"]:
                close_player_button = self.page.locator(
                    f"button[aria-label='{self._get_text('close_audio_player_button')}']"
                )
                if close_player_button.is_visible():
                    close_player_button.first.click()
                return captured_url["value"]

            logger.error("Failed to capture media URL for job %s", job_id)
            return None
        except Exception:
            return None

    def _trigger_browser_download(self, media_url: str, file_name: str) -> Optional[str]:
        """Trigger a Chrome download via an in-page anchor click."""
        import os

        download_dir = self._download_dir()
        before_files = set(os.listdir(download_dir))
        self._reset_download_behavior()

        try:
            self.page.evaluate(
                """([url, name]) => {
                    const anchor = document.createElement('a');
                    anchor.href = url;
                    anchor.download = name;
                    anchor.rel = 'noopener';
                    anchor.style.display = 'none';
                    document.body.appendChild(anchor);
                    anchor.click();
                    anchor.remove();
                }""",
                [media_url, file_name],
            )
        except Exception as error:
            logger.warning("Anchor download trigger failed: %s", error)
            return None

        return self._wait_for_download_file(download_dir, before_files, timeout=300)

    def _fetch_media_in_browser(self, media_url: str) -> Optional[bytes]:
        """Fetch media bytes using the logged-in browser session."""
        try:
            data = self.page.evaluate(
                """async (url) => {
                    const response = await fetch(url);
                    if (!response.ok) {
                        throw new Error(`HTTP ${response.status}`);
                    }
                    const buffer = await response.arrayBuffer();
                    return Array.from(new Uint8Array(buffer));
                }""",
                media_url,
            )
            return bytes(data)
        except Exception as error:
            logger.warning("Browser fetch failed: %s", error)
            return None

    def download_file(
        self,
        job_id: str,
        media_url: Optional[str] = None,
    ) -> Optional[Tuple[bytes, str, int]]:
        """Download audio and save it to DOWNLOAD_DIR on disk.

        Returns:
            Tuple of (file_content, file_name, file_size) or None if failed.
        """
        import os

        try:
            index = int(job_id) - 1
        except ValueError:
            logger.error("Invalid job_id: %s", job_id)
            return None

        download_dir = self._download_dir()
        os.makedirs(download_dir, exist_ok=True)

        if not media_url:
            media_url = self.get_download_url(job_id)
        if media_url:
            file_name = f"audio-{job_id}.m4a"
            save_path = self._trigger_browser_download(media_url, file_name)
            if save_path:
                with open(save_path, "rb") as f:
                    body = f.read()
                logger.info(
                    "Downloaded %d bytes via anchor click to %s",
                    len(body),
                    save_path,
                )
                return body, os.path.basename(save_path), len(body)

            body = self._fetch_media_in_browser(media_url)
            if body:
                file_name = f"audio-{job_id}.m4a"
                save_path = os.path.join(download_dir, file_name)
                with open(save_path, "wb") as f:
                    f.write(body)
                logger.info(
                    "Downloaded %d bytes via browser fetch to %s",
                    len(body),
                    save_path,
                )
                return body, file_name, len(body)

            try:
                response = self.page.context.request.get(
                    media_url,
                    timeout=180000,
                )
                if response.ok:
                    file_name = f"audio-{job_id}.m4a"
                    body = response.body()
                    save_path = os.path.join(download_dir, file_name)
                    with open(save_path, "wb") as f:
                        f.write(body)
                    logger.info(
                        "Downloaded %d bytes from media URL to %s",
                        len(body),
                        save_path,
                    )
                    return body, file_name, len(body)
                logger.error(
                    "Media URL fetch failed: %s %s",
                    response.status,
                    media_url[:120],
                )
            except Exception as fetch_error:
                logger.warning("Media URL fetch failed: %s", fetch_error)

        ui_result = self._download_via_ui(job_id, index, download_dir)
        if ui_result:
            return ui_result

        logger.error("All download strategies failed for job %s", job_id)
        return None

    def _download_via_ui(
        self,
        job_id: str,
        index: int,
        download_dir: str,
    ) -> Optional[Tuple[bytes, str, int]]:
        """Trigger Chrome download and wait for the file on disk."""
        import os

        try:
            parent = self.page.locator("artifact-library")
            items = parent.locator(":scope > *")
            count = items.count()

            if index < 0 or index >= count:
                logger.error("Job %s not found (count=%d)", job_id, count)
                return None

            item = items.nth(index)
            try:
                item.scroll_into_view_if_needed(timeout=2000)
            except Exception:
                pass

            more_btn = item.locator(
                f"button[aria-label='{self._get_text('more_button')}']"
            ).first

            if not more_btn.is_visible():
                logger.error("More button not found")
                return None

            more_btn.click()
            self.page.wait_for_timeout(500)

            download_text = self._get_text("download_menu_item")
            download_menu = self.page.get_by_role(
                "menuitem", name=download_text
            ).first

            if not download_menu.is_visible():
                logger.error("Download menu not found")
                self.page.keyboard.press("Escape")
                return None

            logger.info("Clicking Download...")
            self._reset_download_behavior()
            before_files = set(os.listdir(download_dir))

            try:
                with self.page.expect_download(timeout=5000) as download_info:
                    download_menu.click()
                download = download_info.value
                file_name = download.suggested_filename or f"audio-{job_id}.m4a"
                save_path = os.path.join(download_dir, file_name)
                download.save_as(save_path)
            except Exception as download_error:
                logger.warning(
                    "Playwright download event missed: %s; polling %s",
                    download_error,
                    download_dir,
                )
                save_path = self._wait_for_download_file(
                    download_dir, before_files
                )
                if not save_path:
                    return None
                file_name = os.path.basename(save_path)

            with open(save_path, "rb") as f:
                body = f.read()
            file_size = len(body)
            logger.info(
                "Downloaded %d bytes via UI to %s",
                file_size,
                save_path,
            )
            return body, file_name, file_size

        except Exception as e:
            logger.error("UI download failed: %s", e)
            return None

    def clear_studio(self) -> Dict[str, Any]:
        """Delete all generated audio items."""
        removed = 0
        parent = self.page.locator("artifact-library")
        if parent.count() == 0:
            return {"success": False, "count": 0, "message": "No generated items found"}

        max_attempts = 200
        for _ in range(max_attempts):
            items = parent.locator(":scope > *")
            count = items.count()
            if count == 0:
                break

            item = items.first
            try:
                item.scroll_into_view_if_needed(timeout=2000)
            except Exception:
                pass

            more_btn = item.locator(
                f"button[aria-label='{self._get_text('more_button')}']"
            ).first

            if more_btn.count() == 0 or not more_btn.is_visible():
                logger.warning(
                    "Could not locate more options for generated item.")
                break

            try:
                more_btn.click()
            except Exception as e:
                logger.error(f"Failed to open menu for generated item: {e}")
                break

            delete_menu = self.page.get_by_role(
                "menuitem", name=self._get_text("delete_menu_item")
            ).first

            if delete_menu.count() == 0 or not delete_menu.is_visible():
                logger.warning(
                    "Delete option not found in generated item menu.")
                break

            delete_menu.click()

            confirm_button = self.page.get_by_role(
                "button", name=self._get_text("confirm_delete_button")
            ).first

            if confirm_button.count() == 0 or not confirm_button.is_visible():
                logger.warning("Delete confirmation button not found.")
                break

            try:
                confirm_button.click()
                item.wait_for(state="detached", timeout=2000)
            except Exception as e:
                logger.warning(f"Generated item did not delete cleanly: {e}")

            removed += 1
            self.page.wait_for_timeout(300)

        return {"success": removed > 0, "count": removed}
