"""GitHub REST API client — fetches individual files without cloning."""

import base64
import json
import os
import re
from dataclasses import dataclass, field

import requests

_API_BASE = "https://api.github.com/repos"


@dataclass
class RepoFile:
    path: str
    content: bytes


@dataclass
class ProvidedFile:
    """A file the app bundles for a setting (appspec.json `providedAppFiles`)."""

    setting_id: str
    repo_path: str  # path in the repository
    name: str  # path below the setting's directory: the file name, or relative to a declared directory


@dataclass
class RepoContents:
    appspec: dict
    default_branch: str
    description: str
    author: str
    commit_sha: str
    provided_files: list[ProvidedFile] = field(default_factory=list)


def extract_readme_description(readme_bytes: bytes) -> str:
    text = readme_bytes.decode("utf-8", errors="replace")
    m = re.search(
        r"^##\s+Description\s*\n(.*?)(?=\n##|\Z)",
        text,
        re.DOTALL | re.IGNORECASE | re.MULTILINE,
    )
    return m.group(1).strip() if m else ""


class GitHubClient:
    def __init__(self, token: str | None = None):
        self._session = requests.Session()
        self._session.headers["Accept"] = "application/vnd.github+json"
        self._session.headers["X-GitHub-Api-Version"] = "2022-11-28"
        tok = token or os.environ.get("GITHUB_TOKEN")
        if tok:
            self._session.headers["Authorization"] = f"Bearer {tok}"

    def _fetch_file(self, owner: str, repo: str, path: str, ref: str) -> RepoFile:
        url = f"{_API_BASE}/{owner}/{repo}/contents/{path}?ref={ref}"
        resp = self._session.get(url, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list):
            raise ValueError(f"Expected a file at '{path}', got a directory listing")
        raw = base64.b64decode(data["content"])
        return RepoFile(path=path, content=raw)

    def _resolve_provided_files(self, owner: str, repo: str, ref: str, entries: object) -> list[ProvidedFile]:
        """Every file behind the appspec's `providedAppFiles`, at the packaged commit. An entry's
        `from` is a file or a directory; one that names nothing in the repository is an error,
        since the app would miss it at runtime."""
        if not isinstance(entries, list) or not all(
            isinstance(e, dict) and isinstance(e.get("settingId"), str) and isinstance(e.get("from"), str)
            for e in entries
        ):
            raise ValueError("appspec.json 'providedAppFiles' must be a list of {settingId, from}")
        if not entries:
            return []

        resp = self._session.get(f"{_API_BASE}/{owner}/{repo}/git/trees/{ref}?recursive=1", timeout=30)
        resp.raise_for_status()
        tree = resp.json()
        if tree.get("truncated"):
            raise ValueError(f"{owner}/{repo} has too many files to list its providedAppFiles")
        blobs = [item["path"] for item in tree["tree"] if item["type"] == "blob"]

        files = []
        for entry in entries:
            source = entry["from"].strip("/")
            if source in blobs:
                files.append(ProvidedFile(entry["settingId"], source, source.rsplit("/", 1)[-1]))
                continue
            below = [path for path in blobs if path.startswith(source + "/")]
            if not below:
                raise ValueError(
                    f"providedAppFiles of setting '{entry['settingId']}' names '{entry['from']}', "
                    "which is not in the repository"
                )
            files += [ProvidedFile(entry["settingId"], path, path[len(source) + 1:]) for path in below]
        return files

    def fetch_repo(self, owner: str, repo: str) -> RepoContents:
        repo_meta = self._session.get(f"{_API_BASE}/{owner}/{repo}", timeout=30)
        repo_meta.raise_for_status()
        default_branch = repo_meta.json().get("default_branch", "main")

        # Every file is read at one commit, so the settings match the RFunction.R the CWL pins
        branch_resp = self._session.get(
            f"{_API_BASE}/{owner}/{repo}/branches/{default_branch}", timeout=30
        )
        branch_resp.raise_for_status()
        commit_sha = branch_resp.json()["commit"]["sha"]

        appspec_file = self._fetch_file(owner, repo, "appspec.json", commit_sha)
        appspec = json.loads(appspec_file.content)

        # an app without settings may leave the key out; package_repo reads it with a default
        if not isinstance(appspec, dict):
            raise ValueError(
                f"appspec.json in {owner}/{repo} is not a JSON object. "
                "Is this a valid MoveApps R app repository?"
            )

        provided_files = self._resolve_provided_files(owner, repo, commit_sha, appspec.get("providedAppFiles", []))

        try:
            readme = self._fetch_file(owner, repo, "README.md", commit_sha)
            description = extract_readme_description(readme.content)
        except Exception:
            description = ""

        try:
            owner_resp = self._session.get(f"https://api.github.com/users/{owner}", timeout=30)
            owner_resp.raise_for_status()
            author = owner_resp.json().get("name") or owner
        except Exception:
            author = owner


        return RepoContents(
            appspec=appspec,
            default_branch=default_branch,
            description=description,
            author=author,
            commit_sha=commit_sha,
            provided_files=provided_files,
        )
