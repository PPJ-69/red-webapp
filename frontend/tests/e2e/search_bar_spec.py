from __future__ import annotations

import json
import unittest
from urllib.request import Request, urlopen

from playwright.sync_api import expect, sync_playwright

from frontend.tests.e2e.player_basic_spec import PlayerBasicBrowserTests


class SearchBarBrowserTests(PlayerBasicBrowserTests):
    test_media_player_loads_plays_buffers_and_releases_previous_source = None

    def test_autoplay_loads_the_next_page_from_the_active_tag_search(self) -> None:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                page = browser.new_page()
                page.goto("about:blank")
                fixture = bytes(
                    page.evaluate(
                        """async () => {
                          const canvas = document.createElement("canvas");
                          canvas.width = 160;
                          canvas.height = 90;
                          const context = canvas.getContext("2d");
                          if (!context) throw new Error("Canvas is unavailable.");
                          const mimeType = [
                            "video/webm;codecs=vp8",
                            "video/webm",
                          ].find((type) => MediaRecorder.isTypeSupported(type));
                          if (!mimeType) throw new Error("WebM is unavailable.");
                          const stream = canvas.captureStream(12);
                          const recorder = new MediaRecorder(stream, { mimeType });
                          const chunks = [];
                          recorder.addEventListener("dataavailable", (event) => {
                            if (event.data.size) chunks.push(event.data);
                          });
                          const stopped = new Promise((resolve) =>
                            recorder.addEventListener("stop", resolve, { once: true }),
                          );
                          context.fillStyle = "blue";
                          context.fillRect(0, 0, canvas.width, canvas.height);
                          recorder.start();
                          await new Promise((resolve) => setTimeout(resolve, 1200));
                          recorder.stop();
                          await stopped;
                          for (const track of stream.getTracks()) track.stop();
                          return Array.from(
                            new Uint8Array(
                              await new Blob(chunks, { type: mimeType }).arrayBuffer(),
                            ),
                          );
                        }"""
                    )
                )
                upload = Request(
                    f"http://127.0.0.1:{self.api_port}/__poc/fixture",
                    data=fixture,
                    headers={"Content-Type": "video/webm"},
                    method="POST",
                )
                with urlopen(upload, timeout=5) as response:
                    self.assertEqual(response.status, 200)
                page.add_init_script(
                    """window.IntersectionObserver = class {
                      observe() {}
                      disconnect() {}
                    };"""
                )
                search_requests: list[dict[str, list[str]]] = []
                source_requests: list[str] = []
                page.on(
                    "request",
                    lambda request: source_requests.append(request.url)
                    if "/api/media/" in request.url and "/source" in request.url
                    else None,
                )

                def search(route) -> None:
                    from urllib.parse import parse_qs, urlsplit

                    params = parse_qs(urlsplit(route.request.url).query)
                    search_requests.append(params)
                    if params.get("mode") == ["trending"]:
                        items = [{"id": "trending-item", "title": "Trending"}]
                        has_more = False
                    elif (
                        params.get("tags") == ["Riding"]
                        and params.get("page") == ["1"]
                    ):
                        items = [
                            {
                                "id": "sample-media",
                                "title": "Riding one",
                                "tags": ["Riding"],
                            }
                        ]
                        has_more = True
                    elif (
                        params.get("tags") == ["Riding"]
                        and params.get("page") == ["2"]
                    ):
                        items = [
                            {
                                "id": "sample-media-two",
                                "title": "Riding two",
                                "tags": ["Riding"],
                            }
                        ]
                        has_more = False
                    else:
                        route.fulfill(status=400, body="Unexpected search context")
                        return
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps(
                            {
                                "items": items,
                                "page": int(params.get("page", ["1"])[0]),
                                "limit": 20,
                                "hasMore": has_more,
                            }
                        ),
                    )

                page.route("**/api/search?*", search)
                page.goto(
                    f"http://127.0.0.1:{self.web_port}/",
                    wait_until="networkidle",
                )
                page.get_by_test_id("search-query").fill("#Riding")
                page.get_by_test_id("search-submit").click()
                expect(page.get_by_test_id("result-card")).to_contain_text(
                    "Riding one"
                )
                page.get_by_test_id("result-card").first.locator(
                    "button.card-button"
                ).click()
                page.wait_for_function(
                    """() => {
                      const video = document.querySelector("video");
                      return !!video && video.readyState >= 1;
                    }""",
                    timeout=10000,
                )
                page.get_by_test_id("autoplay-setting").check()
                expect(page.get_by_test_id("media-player")).to_have_attribute(
                    "autoplay", ""
                )
                page.get_by_test_id("media-player").dispatch_event("ended")

                expect(page.get_by_test_id("player-overlay")).to_contain_text(
                    "Riding two"
                )
                riding_requests = [
                    request
                    for request in search_requests
                    if request.get("tags") == ["Riding"]
                ]
                self.assertEqual(
                    [
                        (request.get("mode"), request.get("page"))
                        for request in riding_requests
                    ],
                    [(["search"], ["1"]), (["search"], ["2"])],
                )
                self.assertEqual(
                    [
                        request
                        for request in search_requests
                        if request.get("mode") == ["trending"]
                    ],
                    [search_requests[0]],
                )
                self.assertEqual(
                    sum(
                        "/api/media/sample-media-two/source" in request
                        for request in source_requests
                    ),
                    1,
                )
            finally:
                browser.close()

    def test_creator_autoplay_and_search_change_replace_the_playback_context(
        self,
    ) -> None:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                page = browser.new_page()
                page.goto("about:blank")
                fixture = bytes(
                    page.evaluate(
                        """async () => {
                          const canvas = document.createElement("canvas");
                          canvas.width = 160;
                          canvas.height = 90;
                          const context = canvas.getContext("2d");
                          if (!context) throw new Error("Canvas is unavailable.");
                          const mimeType = [
                            "video/webm;codecs=vp8",
                            "video/webm",
                          ].find((type) => MediaRecorder.isTypeSupported(type));
                          if (!mimeType) throw new Error("WebM is unavailable.");
                          const stream = canvas.captureStream(12);
                          const recorder = new MediaRecorder(stream, { mimeType });
                          const chunks = [];
                          recorder.addEventListener("dataavailable", (event) => {
                            if (event.data.size) chunks.push(event.data);
                          });
                          const stopped = new Promise((resolve) =>
                            recorder.addEventListener("stop", resolve, { once: true }),
                          );
                          context.fillStyle = "blue";
                          context.fillRect(0, 0, canvas.width, canvas.height);
                          recorder.start();
                          await new Promise((resolve) => setTimeout(resolve, 1200));
                          recorder.stop();
                          await stopped;
                          for (const track of stream.getTracks()) track.stop();
                          return Array.from(
                            new Uint8Array(
                              await new Blob(chunks, { type: mimeType }).arrayBuffer(),
                            ),
                          );
                        }"""
                    )
                )
                upload = Request(
                    f"http://127.0.0.1:{self.api_port}/__poc/fixture",
                    data=fixture,
                    headers={"Content-Type": "video/webm"},
                    method="POST",
                )
                with urlopen(upload, timeout=5) as response:
                    self.assertEqual(response.status, 200)

                from urllib.parse import parse_qs, urlsplit

                search_requests: list[dict[str, list[str]]] = []

                def search(route) -> None:
                    params = parse_qs(urlsplit(route.request.url).query)
                    search_requests.append(params)
                    page_number = params.get("page", ["1"])[0]
                    if params.get("mode") == ["trending"]:
                        items = [{"id": "trending-item", "title": "Trending"}]
                        has_more = False
                    elif params.get("q") == ["@sample"]:
                        items = [
                            {
                                "id": "creator-one",
                                "title": "Creator one",
                                "creator": {"id": "sample", "username": "sample"},
                            }
                            if page_number == "1"
                            else {
                                "id": "creator-two",
                                "title": "Creator two",
                                "creator": {"id": "sample", "username": "sample"},
                            }
                        ]
                        has_more = page_number == "1"
                    elif params.get("tags") == ["Amateur"]:
                        items = [
                            {
                                "id": "tag-one",
                                "title": "Amateur one",
                                "tags": ["Amateur"],
                            }
                            if page_number == "1"
                            else {
                                "id": "tag-two",
                                "title": "Amateur two",
                                "tags": ["Amateur"],
                            }
                        ]
                        has_more = page_number == "1"
                    else:
                        route.fulfill(status=400, body="Unexpected search context")
                        return
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps(
                            {
                                "items": items,
                                "page": int(page_number),
                                "limit": 20,
                                "hasMore": has_more,
                            }
                        ),
                    )

                page.route("**/api/search?*", search)
                page.route(
                    "**/api/media/*/source?*",
                    lambda route: route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps(
                            {
                                "playbackUrl": "/api/stream/sample-media?quality=auto",
                                "kind": "relay",
                                "requiresRelay": True,
                                "expiresAt": None,
                            }
                        ),
                    ),
                )
                page.goto(
                    f"http://127.0.0.1:{self.web_port}/",
                    wait_until="networkidle",
                )
                page.get_by_test_id("search-query").fill("@sample")
                page.get_by_test_id("search-submit").click()
                expect(page.get_by_test_id("result-card")).to_contain_text(
                    "Creator one"
                )
                page.get_by_test_id("autoplay-setting").check()
                page.get_by_test_id("result-card").first.locator(
                    "button.card-button"
                ).click()
                page.wait_for_function(
                    """() => {
                      const video = document.querySelector("video");
                      return !!video && video.readyState >= 1;
                    }""",
                    timeout=10000,
                )
                page.get_by_test_id("media-player").dispatch_event("ended")
                expect(page.get_by_test_id("player-overlay")).to_contain_text(
                    "Creator two"
                )

                page.get_by_test_id("search-query").fill("#Amateur")
                page.get_by_test_id("search-submit").click()
                expect(page.get_by_test_id("media-player")).to_have_count(0)
                expect(page.get_by_test_id("result-card")).to_contain_text(
                    "Amateur one"
                )
                expect(page.get_by_test_id("result-grid")).not_to_contain_text(
                    "Creator"
                )
                page.get_by_test_id("result-card").first.locator(
                    "button.card-button"
                ).click()
                page.wait_for_function(
                    """() => {
                      const video = document.querySelector("video");
                      return !!video && video.readyState >= 1;
                    }""",
                    timeout=10000,
                )
                page.get_by_test_id("media-player").dispatch_event("ended")
                expect(page.get_by_test_id("player-overlay")).to_contain_text(
                    "Amateur two"
                )
                expect(page.get_by_test_id("player-overlay")).not_to_contain_text(
                    "Creator"
                )

                creator_requests = [
                    request
                    for request in search_requests
                    if request.get("q") == ["@sample"]
                ]
                tag_requests = [
                    request
                    for request in search_requests
                    if request.get("tags") == ["Amateur"]
                ]
                trending_requests = [
                    request
                    for request in search_requests
                    if request.get("mode") == ["trending"]
                ]
                self.assertEqual(
                    [request.get("page") for request in creator_requests],
                    [["1"], ["2"]],
                )
                self.assertEqual(
                    [request.get("page") for request in tag_requests],
                    [["1"], ["2"]],
                )
                self.assertTrue(
                    all(
                        request.get("mode") == ["search"]
                        for request in creator_requests + tag_requests
                    )
                )
                self.assertEqual(len(trending_requests), 1)
            finally:
                browser.close()

    def test_debounced_tag_suggestions_and_search_parameters(self) -> None:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                page = browser.new_page()
                suggestion_queries: list[str] = []
                search_requests: list[dict[str, str | list[str]]] = []

                def suggest_tags(route) -> None:
                    query = route.request.url.split("q=", maxsplit=1)[-1]
                    suggestion_queries.append(query)
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body='["funny","cute"]',
                    )

                def search(route) -> None:
                    from urllib.parse import parse_qs, urlparse

                    params = parse_qs(urlparse(route.request.url).query)
                    search_requests.append(params)
                    title = (
                        "Trending result"
                        if params.get("mode") == ["trending"]
                        else "Filtered result"
                    )
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=(
                            '{"items":[{"id":"'
                            + title.lower().replace(" ", "-")
                            + '","title":"'
                            + title
                            + '"}],"page":1,"limit":50,"hasMore":false}'
                        ),
                    )

                page.route("**/api/tags/suggest?*", suggest_tags)
                page.route("**/api/search?*", search)
                page.goto(
                    f"http://127.0.0.1:{self.web_port}/",
                    wait_until="networkidle",
                )
                expect(page.get_by_test_id("search-status")).to_have_text(
                    "1 results loaded."
                )
                expect(page.get_by_test_id("result-card")).to_contain_text(
                    "Trending result"
                )
                self.assertEqual(
                    search_requests,
                    [
                        {
                            "mode": ["trending"],
                            "order": ["trending"],
                            "page": ["1"],
                            "limit": ["20"],
                        }
                    ],
                )
                search_requests.clear()
                query = page.get_by_test_id("search-query")
                query.fill("halibell")
                expect(page.get_by_test_id("tag-suggestions")).to_have_count(0)
                self.assertEqual(suggestion_queries, [])
                query.fill("cats #fu")
                expect(page.get_by_test_id("tag-suggestions")).to_be_visible()
                expect(page.get_by_test_id("tag-suggestion").first).to_have_text(
                    "#funny"
                )
                self.assertEqual(suggestion_queries, ["fu"])
                page.get_by_test_id("tag-suggestion").first.click()
                expect(page.get_by_test_id("search-query")).to_have_value(
                    "cats #funny "
                )
                expect(page.get_by_test_id("query-chips")).to_contain_text("#funny")

                query.fill("cats #funny @alice")
                page.get_by_test_id("search-order").select_option("score")
                page.get_by_test_id("search-limit").fill("50")
                page.get_by_test_id("search-limit").dispatch_event("change")
                page.get_by_test_id("search-submit").click()

                expect(page.get_by_test_id("search-status")).to_have_text(
                    "1 results loaded."
                )
                expect(page.get_by_test_id("result-card")).to_contain_text(
                    "Filtered result"
                )
                expect(page.get_by_test_id("result-grid")).not_to_contain_text(
                    "Trending result"
                )
                self.assertEqual(
                    search_requests,
                    [
                        {
                            "q": ["cats @alice"],
                            "tags": ["funny"],
                            "mode": ["search"],
                            "order": ["score"],
                            "page": ["1"],
                            "limit": ["50"],
                        }
                    ],
                )
                query.focus()
                query.press("Space")
                expect(query).to_have_value("cats #funny @alice ")
                expect(page.get_by_test_id("media-player")).to_have_count(0)
            finally:
                browser.close()


def load_tests(
    loader: unittest.TestLoader,
    standard_tests: unittest.TestSuite,
    pattern: str | None,
) -> unittest.TestSuite:
    del standard_tests, pattern
    return loader.loadTestsFromTestCase(SearchBarBrowserTests)


if __name__ == "__main__":
    unittest.main()
