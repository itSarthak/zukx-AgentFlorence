import hashlib

import pytest

from agentflorence.api.client import ApiError
from tests.support.harness import Harness

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "article",
    ["# Title\r\n\r\nA **bold** idea.\r\nSecond line.  \n", "plain text, no markup: ünïcode ✓"],
)
def test_article_is_stored_byte_for_byte(app: Harness, article: str) -> None:
    run = app.client.start(article, {"models": ["fake-writer-good"]})
    digest = hashlib.sha256(article.encode()).hexdigest()
    assert app.client.inspect(run["id"])["article_hash"] == digest
    assert app.services.artifacts.get(digest) == article.encode()


@pytest.mark.parametrize("article", ["", "   \n\t ", "x" * 50_001])
def test_empty_and_oversized_articles_are_refused(app: Harness, article: str) -> None:
    with pytest.raises(ApiError) as error:
        app.client.start(article, {"models": ["fake-writer-good"]})
    assert error.value.status == 422
    assert app.client.runs() == []


def test_the_limit_itself_is_accepted(app: Harness) -> None:
    app.client.start("x" * 50_000, {"models": ["fake-writer-good"]})


def test_unknown_model_is_refused_before_anything_is_queued(app: Harness) -> None:
    with pytest.raises(ApiError) as error:
        app.client.start("An idea.", {"models": ["no-such-model"]})
    assert error.value.status == 422
    assert app.client.runs() == []
