from github_pipeline import add_issue_number, clean


def test_clean_drops_body_reactions_and_avatar_urls() -> None:
    item = {
        "id": 1,
        "body": "text",
        "reactions": {"+1": 1},
        "author_association": "NONE",
        "user": {"login": "a", "type": "User", "avatar_url": "x"},
        "assignees": [{"login": "b", "avatar_url": "y"}],
    }
    assert clean(item) == {
        "id": 1,
        "author_association": "NONE",
        "user": {"login": "a", "type": "User"},
        "assignees": [{"login": "b"}],
    }


def test_add_issue_number() -> None:
    comment = {"issue_url": "https://api.github.com/repos/dlt-hub/dlt/issues/2745"}
    assert add_issue_number(comment)["issue_number"] == 2745
