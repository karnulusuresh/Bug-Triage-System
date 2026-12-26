
import pytest
from unittest.mock import Mock

from src.ingestion.github_client import (
    GitHubClient,
    GitHubAPIError
)


@pytest.fixture
def client():
    return GitHubClient(
        token="test_token",
        owner="microsoft",
        repo="vscode"
    )


def test_client_initialization(client):
    assert client.owner == "microsoft"
    assert client.repo == "vscode"

    assert (
        client.session.headers["Authorization"]
        == "Bearer test_token"
    )


def test_missing_token(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    with pytest.raises(ValueError):
        GitHubClient(
            token=None,
            owner="microsoft",
            repo="vscode"
        )


def test_rest_get(client):
    mock_response = Mock()
    mock_response.json.return_value = {
        "full_name": "microsoft/vscode"
    }

    client._request = Mock(
        return_value=mock_response
    )

    result = client.get("/repos/microsoft/vscode")

    assert result["full_name"] == "microsoft/vscode"


def test_graphql_success(client):
    mock_response = Mock()

    mock_response.json.return_value = {
        "data": {
            "repository": {
                "name": "vscode"
            }
        }
    }

    client._request = Mock(
        return_value=mock_response
    )

    result = client.post_graphql(
        "query { repository { name } }"
    )

    assert result["repository"]["name"] == "vscode"


def test_graphql_error(client):
    mock_response = Mock()

    mock_response.json.return_value = {
        "errors": [
            {"message": "Invalid query"}
        ]
    }

    client._request = Mock(
        return_value=mock_response
    )

    with pytest.raises(GitHubAPIError):
        client.post_graphql("invalid query")


def test_pagination(client):
    page_one = Mock()
    page_one.json.return_value = [
        {"number": 1},
        {"number": 2}
    ]

    page_one.links = {
        "next": {
            "url": "https://api.github.com/page2"
        }
    }

    page_two = Mock()
    page_two.json.return_value = [
        {"number": 3}
    ]

    page_two.links = {}

    client._request = Mock(
        side_effect=[page_one, page_two]
    )

    result = client.paginate(
        "/repos/microsoft/vscode/issues"
    )

    assert len(result) == 3
    assert [item["number"] for item in result] == [
        1, 2, 3
    ]


def test_issue_endpoint(client):
    mock_response = Mock()

    mock_response.json.return_value = {
        "number": 100,
        "title": "Test bug"
    }

    client._request = Mock(
        return_value=mock_response
    )

    result = client.get_issue(100)

    assert result["number"] == 100
    assert result["title"] == "Test bug"


def test_invalid_api_response(client):
    mock_response = Mock()

    mock_response.json.return_value = {
        "unexpected": "object"
    }

    mock_response.links = {}

    client._request = Mock(
        return_value=mock_response
    )

    with pytest.raises(GitHubAPIError):
        client.paginate("/test")
