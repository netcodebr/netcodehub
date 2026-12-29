
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

# ==========================================================
# CONFIGURAÇÕES
# ==========================================================

GITHUB_USER = "netcodebr"
TOKEN = os.environ.get("GH_PUBLIC_TOKEN", "").strip()

OUTPUT_FILE = "catalog.json"

API_BASE = "https://api.github.com"

HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "NETCODE-HUB-Scanner",
    "X-GitHub-Api-Version": "2022-11-28",
}

if TOKEN:
    HEADERS["Authorization"] = f"Bearer {TOKEN}"


# ==========================================================
# REQUISIÇÕES À API
# ==========================================================

def request_json(url, retries=3):
    for attempt in range(retries):
        req = urllib.request.Request(url, headers=HEADERS)

        try:
            with urllib.request.urlopen(req, timeout=40) as response:
                return json.loads(response.read().decode("utf-8"))

        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", errors="replace")

            if error.code == 404:
                return None

            if error.code in (403, 429):
                remaining = error.headers.get("X-RateLimit-Remaining")
                reset = error.headers.get("X-RateLimit-Reset")

                if remaining == "0" and reset:
                    wait_seconds = max(
                        int(reset) - int(time.time()) + 2, 1
                    )

                    if attempt < retries - 1:
                        print(
                            f"Limite da API atingido. "
                            f"Aguardando {wait_seconds} segundos..."
                        )
                        time.sleep(min(wait_seconds, 120))
                        continue

            raise RuntimeError(
                f"GitHub API HTTP {error.code}: {body}"
            )

        except urllib.error.URLError as error:
            if attempt < retries - 1:
                time.sleep(3)
                continue

            raise RuntimeError(
                f"Erro de conexão com GitHub: {error}"
            )

    return None


# ==========================================================
# BUSCAR TODOS OS REPOSITÓRIOS PÚBLICOS
# ==========================================================

def get_repositories():
    print("\nBuscando repositórios públicos...")

    repositories = []
    page = 1

    while True:
        url = (
            f"{API_BASE}/users/{GITHUB_USER}/repos"
            f"?type=owner&per_page=100&page={page}"
        )

        batch = request_json(url)

        if not batch:
            break

        repositories.extend(batch)

        print(f"Página {page}: {len(batch)} repositórios")

        if len(batch) < 100:
            break

        page += 1

    # Excluir repositórios arquivados e privados
    repositories = [
        repo for repo in repositories
        if not repo.get("private", True)
        and not repo.get("archived", False)
    ]

    print(f"Total de repositórios públicos: {len(repositories)}")

    return repositories


# ==========================================================
# DESCOBRIR A URL DO GITHUB PAGES
# ==========================================================

def get_pages_url(repo):
    owner = repo["owner"]["login"]
    name = repo["name"]

    # Primeiro tenta consultar a configuração do Pages
    url = f"{API_BASE}/repos/{owner}/{name}/pages"
    pages = request_json(url)

    if pages and pages.get("html_url"):
        return pages["html_url"].rstrip("/") + "/"

    # Fallback para o endereço padrão do GitHub Pages
    if name.lower() == f"{owner.lower()}.github.io":
        return f"https://{owner}.github.io/"

    return f"https://{owner}.github.io/{name}/"


# ==========================================================
# BUSCAR ARQUIVOS INDEX.HTML NA ÁRVORE DO REPOSITÓRIO
# ==========================================================

def get_repository_tree(repo):
    owner = repo["owner"]["login"]
    name = repo["name"]
    branch = repo.get("default_branch") or "main"

    encoded_branch = urllib.parse.quote(branch, safe="")

    url = (
        f"{API_BASE}/repos/{owner}/{name}"
        f"/git/trees/{encoded_branch}?recursive=1"
    )

    result = request_json(url)

    if not result:
        return []

    if result.get("truncated"):
        print(
            f"Aviso: árvore de {name} foi truncada pela API."
        )

    return result.get("tree", [])


# ==========================================================
# CONVERTER CAMINHO EM URL
# ==========================================================

def build_app_url(base_url, path):
    directory = path.rsplit("/", 1)[0] if "/" in path else ""

    if directory:
        return base_url.rstrip("/") + "/" + directory + "/"

    return base_url.rstrip("/") + "/"


# ==========================================================
# DESCOBRIR APLICAÇÕES
# ==========================================================

def scan_repository(repo):
    name = repo["name"]
    owner = repo["owner"]["login"]

    print(f"\nAnalisando: {owner}/{name}")

    base_url = get_pages_url(repo)

    tree = get_repository_tree(repo)

    applications = []

    for item in tree:
        if item.get("type") != "blob":
            continue

        path = item.get("path", "")

        if path.lower().split("/")[-1] != "index.html":
            continue

        # Ignorar arquivos dentro de diretórios ocultos
        parts = path.split("/")

        if any(part.startswith(".") for part in parts):
            continue

        app_url = build_app_url(base_url, path)

        app_name = (
            parts[-2] if len(parts) > 1
            else name
        )

        applications.append({
            "name": app_name,
            "repository": name,
            "path": path,
            "url": app_url,
            "description": repo.get("description") or "",
            "updated_at": repo.get("updated_at"),
            "icon": "",
        })

        print(f"  Aplicação encontrada: {app_url}")

    return applications


# ==========================================================
# ELIMINAR DUPLICADOS
# ==========================================================

def remove_duplicates(applications):
    unique = {}
    for app in applications:
        unique[app["url"]] = app

    return sorted(
        unique.values(),
        key=lambda item: (
            item["repository"].lower(),
            item["path"].lower()
        )
    )


# ==========================================================
# EXECUÇÃO PRINCIPAL
# ==========================================================

def main():
    print("========================================")
    print("       NETCODE HUB SCANNER")
    print("========================================")

    if not TOKEN:
        print(
            "Aviso: token não encontrado. "
            "Tentando usar API pública sem autenticação."
        )

    repositories = get_repositories()

    all_applications = []

    for repo in repositories:
        try:
            applications = scan_repository(repo)
            all_applications.extend(applications)

        except Exception as error:
            print(
                f"Erro ao analisar {repo['name']}: {error}"
            )

    all_applications = remove_duplicates(all_applications)

    catalog = {
        "name": "NETCODE HUB",
        "owner": GITHUB_USER,
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "total": len(all_applications),
        "applications": all_applications,
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as file:
        json.dump(
            catalog,
            file,
            ensure_ascii=False,
            indent=2
        )

    print("\n========================================")
    print("       SCANNER FINALIZADO")
    print("========================================")
    print(f"Repositórios analisados: {len(repositories)}")
    print(f"Aplicações encontradas: {len(all_applications)}")
    print(f"Catálogo salvo em: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
