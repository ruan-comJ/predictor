#!/bin/bash
# ===== GitHub Automated Deploy =====
# Uso: ./github_deploy.sh [--repo owner/repo] [--branch main] [--private] [--description "..."]
# Usa github-toolkit (gh CLI ou git+curl) para deploy automatizado

set -euo pipefail

# Config
REPO=""
BRANCH="main"
PRIVATE=false
DESCRIPTION=""
FORCE=false

# Cores
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log_info()  { echo -e "${GREEN}[INFO]${NC} $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $*"; }

usage() {
    cat << EOF
Uso: $0 [OPÇÕES]

Opções:
  --repo OWNER/REPO      Repositório GitHub (ex: ruan-comJ/predictor)
  --branch BRANCH        Branch para push (default: main)
  --private              Cria repo privado (default: public)
  --description "DESC"   Descrição do repositório
  --force                Força push mesmo se repo não estiver limpo
  -h, --help             Mostra esta ajuda

Exemplos:
  $0 --repo ruan-comJ/predictor
  $0 --repo meu-user/meu-projeto --branch develop --private --description "Meu projeto"
EOF
    exit 1
}

# Parse args
while [[ $# -gt 0 ]]; do
    case $1 in
        --repo) REPO="$2"; shift 2 ;;
        --branch) BRANCH="$2"; shift 2 ;;
        --private) PRIVATE=true; shift ;;
        --description) DESCRIPTION="$2"; shift 2 ;;
        --force) FORCE=true; shift ;;
        -h|--help) usage ;;
        *) log_error "Opção desconhecida: $1"; usage ;;
    esac
done

[[ -z "$REPO" ]] && { log_error "Repo é obrigatório: --repo owner/repo"; usage; }

# Extrai owner e repo
OWNER=$(echo "$REPO" | cut -d/ -f1)
REPO_NAME=$(echo "$REPO" | cut -d/ -f2)
[[ -z "$OWNER" || -z "$REPO_NAME" ]] && { log_error "Formato inválido: use owner/repo"; exit 1; }

log_info "=== GitHub Deploy ==="
log_info "Repo: $OWNER/$REPO_NAME"
log_info "Branch: $BRANCH"
log_info "Private: $PRIVATE"

# ===== Auth Detection (github-toolkit style) =====
detect_auth() {
    if command -v gh &>/dev/null && gh auth status &>/dev/null; then
        AUTH_METHOD="gh"
        log_info "Auth: gh CLI"
        return 0
    elif [[ -n "$GITHUB_TOKEN" ]]; then
        AUTH_METHOD="curl"
        log_info "Auth: GITHUB_TOKEN env"
        return 0
    elif [[ -f ~/.git-credentials ]] && grep -q "github.com" ~/.git-credentials 2>/dev/null; then
        AUTH_METHOD="git"
        export GITHUB_TOKEN=$(grep "github.com" ~/.git-credentials | head -1 | sed 's|https://[^:]*:\([^@]*\)@.*|\1|')
        log_info "Auth: git credentials"
        return 0
    else
        log_error "Nenhuma autenticação GitHub encontrada"
        log_info "Configure uma das opções:"
        log_info "  1. gh auth login"
        log_info "  2. export GITHUB_TOKEN=seu_token"
        log_info "  3. git config --global credential.helper store + git ls-remote"
        return 1
    fi
}

detect_auth || exit 1

# ===== Git Config =====
git config --global user.name "${GIT_USER_NAME:-$(gh api user --jq .name 2>/dev/null || echo 'Auto Deploy')}"
git config --global user.email "${GIT_USER_EMAIL:-$(gh api user --jq .email 2>/dev/null || echo 'deploy@localhost')}"

# ===== Repo Operations =====
repo_exists() {
    if [[ "$AUTH_METHOD" == "gh" ]]; then
        gh repo view "$OWNER/$REPO_NAME" &>/dev/null
    else
        curl -s -H "Authorization: token $GITHUB_TOKEN" \
            "https://api.github.com/repos/$OWNER/$REPO_NAME" | grep -q '"full_name"'
    fi
}

create_repo() {
    log_info "Criando repositório $OWNER/$REPO_NAME..."
    local visibility="--public"
    [[ "$PRIVATE" == "true" ]] && visibility="--private"
    local desc_flag=""
    [[ -n "$DESCRIPTION" ]] && desc_flag="--description \"$DESCRIPTION\""
    
    if [[ "$AUTH_METHOD" == "gh" ]]; then
        eval "gh repo create \"$OWNER/$REPO_NAME\" $visibility $desc_flag --clone=false"
    else
        local vis="true"
        [[ "$PRIVATE" == "true" ]] && vis="false"
        curl -X POST -H "Authorization: token $GITHUB_TOKEN" \
            -d "{\"name\":\"$REPO_NAME\",\"private\":$vis,\"description\":\"$DESCRIPTION\"}" \
            "https://api.github.com/user/repos" >/dev/null
    fi
    log_info "Repositório criado"
}

# ===== Main =====
main() {
    log_info "Verificando repositório..."
    
    if repo_exists; then
        log_info "Repositório já existe"
    else
        create_repo
    fi
    
    # Git operations
    log_info "Configurando git..."
    git init
    git checkout -B "$BRANCH"
    git add .
    
    if [[ -n "$(git status --porcelain)" ]] || [[ "$FORCE" == "true" ]]; then
        git commit -m "feat: deploy $(date '+%Y-%m-%d %H:%M')" || true
    fi
    
    # Push
    log_info "Enviando para GitHub..."
    if [[ "$AUTH_METHOD" == "gh" ]]; then
        gh repo set-default "$OWNER/$REPO_NAME" 2>/dev/null || true
    fi
    
    # Push with auth
    local remote_url
    if [[ "$AUTH_METHOD" == "curl" ]]; then
        remote_url="https://$GITHUB_TOKEN@github.com/$OWNER/$REPO_NAME.git"
    else
        remote_url="https://github.com/$OWNER/$REPO_NAME.git"
    fi
    
    git remote remove origin 2>/dev/null || true
    git remote add origin "$remote_url"
    
    git push -u origin "$BRANCH" ${FORCE:+--force}
    
    log_info "=== Deploy Concluído ==="
    log_info "Repo: https://github.com/$OWNER/$REPO_NAME"
    log_info "Branch: $BRANCH"
}

main "$@"