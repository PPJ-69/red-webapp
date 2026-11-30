import unittest
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from backend.app.domain.models import SearchQuery
from backend.app.upstream.redgifs_client import RedgifsClient
from backend.tests.contract.provider_contract import ProviderContract

FIXTURES = {
    "get:/gifs/search": {
        "gifs": [
            {
                "id": "sample-media",
                "userName": "sample",
                "tags": ["sample", "test"],
                "width": 640,
                "height": 360,
                "duration": 12.5,
                "urls": {
                    "hd": "https://cdn.example.invalid/media/sample-hd.mp4",
                    "sd": "https://cdn.example.invalid/media/sample-sd.mp4",
                    "thumbnail": "https://images.example.invalid/sample.jpg",
                    "poster": "https://images.example.invalid/sample-poster.jpg",
                },
            }
        ],
        "page": 1,
        "pages": 1,
    },
    "get:/search/gifs": {
        "gifs": [
            {
                "id": "sample-media",
                "userName": "sample",
                "tags": ["sample", "test"],
                "width": 640,
                "height": 360,
                "duration": 12.5,
                "urls": {
                    "hd": "https://cdn.example.invalid/media/sample-hd.mp4",
                    "sd": "https://cdn.example.invalid/media/sample-sd.mp4",
                },
            }
        ],
        "page": 1,
        "pages": 1,
    },
    "get:/feeds/trending/popular": {
        "gifs": [],
        "page": 1,
        "pages": 1,
    },
    "get:/users/sample/search": {
        "gifs": [],
        "page": 1,
        "pages": 1,
    },
    "get:/gifs/sample-media": {
        "gif": {
            "id": "sample-media",
            "description": "Example item",
            "userName": "sample",
            "tags": ["sample", "test"],
            "width": 640,
            "height": 360,
            "duration": 12.5,
            "urls": {
                "hd": "https://cdn.example.invalid/media/sample-hd.mp4",
                "sd": "https://cdn.example.invalid/media/sample-sd.mp4",
                "thumbnail": "https://images.example.invalid/sample.jpg",
                "poster": "https://images.example.invalid/sample-poster.jpg",
            },
        }
    },
    "get:/users/sample": {
        "user": {"id": "sample", "username": "sample", "displayName": "Sample User"},
    },
}


class RedgifsMediaContractTests(ProviderContract, unittest.IsolatedAsyncioTestCase):
    def make_provider(self):
        return RedgifsClient(fixtures=FIXTURES)

    async def test_empty_browse_uses_live_trending_feed(self) -> None:
        result = await self.make_provider().search(SearchQuery(mode="trending"))

        self.assertEqual(result.page, 1)
        self.assertFalse(result.has_more)

    async def test_creator_query_uses_live_user_feed(self) -> None:
        result = await self.make_provider().search(
            SearchQuery(query="@sample", order="latest")
        )

        self.assertEqual(result.page, 1)
        self.assertFalse(result.has_more)

    async def test_tag_suggestions_are_derived_from_tag_search_results(self) -> None:
        provider = self.make_provider()
        with patch.object(provider, "_request_json", new_callable=AsyncMock) as request:
            request.return_value = FIXTURES["get:/gifs/search"]

            suggestions = await provider.suggest_tags("sam")

        self.assertEqual(suggestions, ["sample"])
        request.assert_awaited_once_with(
            "GET",
            "/gifs/search",
            params={"search_text": "sam", "type": "g", "page": 1, "count": 20},
        )

    async def test_text_search_uses_gifs_search_endpoint(self) -> None:
        provider = self.make_provider()
        with patch.object(provider, "_request_json", new_callable=AsyncMock) as request:
            request.return_value = FIXTURES["get:/gifs/search"]

            result = await provider.search(
                SearchQuery(query="japan", tags=["cute"])
            )

        self.assertEqual([item.id for item in result.items], ["sample-media"])
        request.assert_awaited_once_with(
            "GET",
            "/gifs/search",
            params={
                "page": 1,
                "count": 20,
                "search_text": "japan cute",
                "type": "g",
            },
        )

    async def test_tag_only_search_uses_gifs_search_endpoint(self) -> None:
        provider = self.make_provider()
        with patch.object(provider, "_request_json", new_callable=AsyncMock) as request:
            request.return_value = FIXTURES["get:/gifs/search"]

            result = await provider.search(SearchQuery(tags=["sample"]))

        self.assertEqual([item.id for item in result.items], ["sample-media"])
        self.assertIn("sample", result.items[0].tags)
        request.assert_awaited_once_with(
            "GET",
            "/gifs/search",
            params={
                "page": 1,
                "count": 20,
                "search_text": "sample",
                "type": "g",
            },
        )

    async def test_creator_and_plain_text_queries_use_distinct_upstream_routes(
        self,
    ) -> None:
        provider = self.make_provider()
        with patch.object(provider, "_request_json", new_callable=AsyncMock) as request:
            request.return_value = FIXTURES["get:/gifs/search"]

            await provider.search(SearchQuery(query="@sample"))
            request.assert_awaited_once_with(
                "GET",
                "/users/sample/search",
                params={"page": 1, "count": 20},
            )

            request.reset_mock()
            await provider.search(SearchQuery(query="halibell"))
            request.assert_awaited_once_with(
                "GET",
                "/gifs/search",
                params={
                    "page": 1,
                    "count": 20,
                    "search_text": "halibell",
                    "type": "g",
                },
            )

    async def test_client_fetches_temporary_token_without_a_configured_token(
        self,
    ) -> None:
        auth_http = AsyncMock()
        response = MagicMock()
        response.json.return_value = {"token": "local-test-token"}
        auth_http.get.return_value = response
        transport = AsyncMock()

        with patch(
            "backend.app.upstream.redgifs_client.httpx.AsyncClient",
            return_value=auth_http,
        ) as client_factory:
            provider = RedgifsClient(
                base_url="https://api.example.invalid/v2",
                transport=transport,
            )
            try:
                await provider.authenticate()
            finally:
                await provider.aclose()

        client_factory.assert_called_once()
        auth_http.get.assert_awaited_once_with(
            "https://api.example.invalid/v2/auth/temporary"
        )
        auth_http.aclose.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
