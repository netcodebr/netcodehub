
import os
import json
import urllib.request
import urllib.error
from datetime import datetime, timezone
from urllib.parse import quote

TOKEN = os.environ["GH_PUBLIC_TOKEN"]
USERNAME = os.environ.get("GITHUB_USERNAME", "netcodebr")

API = "https://api.github.com"

HEADERS = {
    "Accept": "application/vnd.github+json",
    "Authorization": f"Bearer {TOKEN}",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "NETCODE-HUB-Scanner"
}


def request_json(url):
    req = urllib.request.Request(url, headers=HEADERS)

    try:
        with urllib.request.urlopen(req, timeout=40) as response:
            return json.loads(response.read().decode("utf-8"))

    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"GitHub API HTTP {error.code}: {body}"
        )


def get_repositories():
    repositories = []
    page = 1

    while True:
        url = (
            f"{API}/users/{quote(USERNAME)}/repos"
            f"?type=owner&per_page=100&page={page}"
        )

        batch = request_json(url)

        repositories.extend(batch)

        if len(batch) < 100:
            break

        page += 1

    return [
        repo for repo in repositories
        if not repo.get("archived")
        and not repo.get("disabled")
    ]


def get_pages(repo):
    url = (
        f"{API}/repos/{USERNAME}/"
        f"{repo['name']}/pages"
    )

    try:
        return request_json(url)

    except RuntimeError as error:
        if "HTTP 404" in str(error):
            return None
        raise


def get_tree(repo):
    branch = quote(repo["default_branch"], safe="")

    url = (
        f"{API}/repos/{USERNAME}/"
        f"{repo['name']}/git/trees/{branch}?recursive=1"
    )

    return request_json(url)


def get_base_url(repo, pages):
    if pages and pages.get("html_url"):
        return pages["html_url"].rstrip("/")

    if repo["name"].lower() == (
        USERNAME.lower() + ".github.io"
    ):
        return f"https://{USERNAME}.github.io"

    return (
        f"https://{USERNAME}.github.io/"
        f"{repo['name']}"
    )


def make_url(base, folder):
    folder = "/".join(
        quote(part, safe="")
        for part in folder.split("/")
        if part
    )

    if folder:
        return f"{base.rstrip('/')}/{folder}/"

    return base.rstrip("/") + "/"


def scan_repository(repo):
    print("Analisando:", repo["full_name"])

    pages = get_pages(repo)
    tree = get_tree(repo)

    source = ""

    if pages:
        source = (
            pages.get("source", {}).get("path", "")
            or ""
        ).strip("/")

    base = get_base_url(repo, pages)

    applications = []

    for item in tree.get("tree", []):

        if item.get("type") != "blob":
            continue

        path = item.get("path", "")

        if path.split("/")[-1].lower() != "index.html":
            continue

        if source:
            if not (
                path == source + "/index.html"
                or path.startswith(source + "/")
            ):
                continue

            relative = path[len(source):].lstrip("/")

        else:
            relative = path

        folder = relative.rsplit("/", 1)[0] if "/" in relative else ""

        parts = [
            part for part in folder.split("/")
            if part
        ]

        name = parts[-1] if parts else repo["name"]

        url = make_url(base, folder)

        applications.append({
            "name": name.replace("-", " ").replace("_", " ").title(),
            "repo": repo["full_name"],
            "description": (
                repo.get("description")
                or "Aplicação HTML encontrada no GitHub."
            ),
            "url": url,
            "path": path,
            "icon": "🌐",
            "pagesConfigured": bool(pages),
            "pagesStatus": (
                pages.get("status", "unknown")
                if pages else "unknown"
            ),
            "updated": repo.get("updated_at")
        })

    return applications


def main():
    print("Iniciando NETCODE HUB Scanner...")

    repositories = get_repositories()

    print("Repositórios:", len(repositories))

    all_apps = []
    errors = []

    for repo in repositories:
        try:
            apps = scan_repository(repo)
            all_apps.extend(apps)

        except Exception as error:
            print("Erro:", repo["full_name"], str(error))

            errors.append({
                "repository": repo["full_name"],
                "error": str(error)
            })

    # Elimina URLs duplicadas.
    unique = {}

    for app in all_apps:
        unique[app["url"]] = app

    catalog = {
        "username": USERNAME,
        "generatedAt": datetime.now(
            timezone.utc
        ).isoformat(),
        "repositoriesScanned": len(repositories),
        "applicationsFound": len(unique),
        "errorsCount": len(errors),
        "applications": sorted(
            unique.values(),
            key=lambda item: item["name"].lower()
        ),
        "errors": errors
    }

    with open(
        "catalog.json",
        "w",
        encoding="utf-8"
    ) as file:
        json.dump(
            catalog,
            file,
            ensure_ascii=False,
            indent=2
        )

    print("Catálogo gerado:", len(unique), "aplicações")
    print("Erros:", len(errors))


if __name__ == "__main__":
    main()
