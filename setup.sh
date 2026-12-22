#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/1vtrip/project.git}"
BRANCH="${BRANCH:-main}"
APP_DIR="${APP_DIR:-/opt/schedule-bot}"
APP_USER="${APP_USER:-schedulebot}"
SERVICE=schedule-bot

if [ "$(id -u)" -ne 0 ]; then
    echo "Запусти скрипт от root: sudo bash setup.sh" >&2
    exit 1
fi

as_app() {
    runuser -u "$APP_USER" -- "$@"
}

echo "==> Пакеты"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q git cmake g++ make pkg-config libcurl4-openssl-dev libsqlite3-dev \
    python3 python3-venv ca-certificates

echo "==> Пользователь $APP_USER"
if ! id -u "$APP_USER" >/dev/null 2>&1; then
    useradd --system --home-dir "$APP_DIR" --shell /usr/sbin/nologin "$APP_USER"
fi
install -d -o "$APP_USER" -g "$APP_USER" "$APP_DIR"

echo "==> Код из $REPO_URL ($BRANCH)"
if [ -d "$APP_DIR/.git" ]; then
    as_app git -C "$APP_DIR" fetch origin "$BRANCH"
    as_app git -C "$APP_DIR" checkout -q "$BRANCH"
    as_app git -C "$APP_DIR" reset -q --hard "origin/$BRANCH"
else
    as_app git clone -q --branch "$BRANCH" "$REPO_URL" "$APP_DIR"
fi

echo "==> Сборка C++-модуля"
as_app cmake -S "$APP_DIR/cpp_core" -B "$APP_DIR/cpp_core/build" -DCMAKE_BUILD_TYPE=Release
as_app cmake --build "$APP_DIR/cpp_core/build" -j 1

echo "==> Python-окружение"
BOT_DIR="$APP_DIR/bot_skeleton"
if [ ! -x "$BOT_DIR/.venv/bin/python" ]; then
    as_app python3 -m venv "$BOT_DIR/.venv"
fi
as_app "$BOT_DIR/.venv/bin/python" -m pip install -q --upgrade pip
as_app "$BOT_DIR/.venv/bin/python" -m pip install -q -r "$BOT_DIR/requirements.txt"

if [ ! -f "$BOT_DIR/.env" ]; then
    install -m 600 -o "$APP_USER" -g "$APP_USER" "$BOT_DIR/.env.example" "$BOT_DIR/.env"
fi

echo "==> Сервис $SERVICE"
sed -e "s|/opt/schedule-bot|$APP_DIR|g" -e "s|=schedulebot|=$APP_USER|g" \
    "$APP_DIR/deploy/schedule-bot.service" > "/etc/systemd/system/$SERVICE.service"

if [ ! -d /run/systemd/system ]; then
    echo "systemd не запущен: сервис установлен, но не включён"
    exit 0
fi
systemctl daemon-reload
systemctl enable -q "$SERVICE"

if grep -q '^BOT_TOKEN=123456:ABC' "$BOT_DIR/.env"; then
    echo
    echo "Осталось вписать токен бота:"
    echo "  sudo nano $BOT_DIR/.env"
    echo "  sudo systemctl restart $SERVICE"
    exit 0
fi

systemctl restart "$SERVICE"
sleep 3
systemctl --no-pager --lines=10 status "$SERVICE" || true
