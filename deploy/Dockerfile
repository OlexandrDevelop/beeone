# syntax=docker/dockerfile:1
# Один образ BeeOne: ядро (core/) і облік (app/) з цього самого репозиторію. Контекст збірки — корінь репозиторію.
FROM frappe/bench@sha256:c035a1de96da6766069a965617440fd2e0220b0702c5ee4fca611b55906c12ed AS build
# Шрифт друкованих форм — Arial; Liberation Sans має ті самі ширини літер, без нього PDF бере ширший DejaVu Sans
USER root
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends fonts-liberation && rm -rf /var/lib/apt/lists/*
USER frappe
# bench init бере ядро з git-репозиторію: core/ комітиться в тимчасовий локальний репозиторій
COPY --chown=frappe:frappe core /tmp/beeone-core
RUN cd /tmp/beeone-core && git init -q && git add -A && \
    git -c user.name=build -c user.email=build@beeone.tech commit -qm "BeeOne core" && \
    bench init --frappe-path /tmp/beeone-core --frappe-branch "$(git -C /tmp/beeone-core branch --show-current)" \
        --no-procfile --no-backups --skip-redis-config-generation /home/frappe/frappe-bench && \
    rm -rf /tmp/beeone-core
WORKDIR /home/frappe/frappe-bench
COPY --chown=frappe:frappe app /home/frappe/frappe-bench/apps/beeone_app
RUN ./env/bin/pip install -e apps/beeone_app && \
    printf '\n%s\n' beeone_app >> sites/apps.txt
# Доробки клієнтів (приватний репозиторій beeone-clients): CLIENT_APPS="beeone_vimax …" і build secret clients_key —
# deploy key репозиторію в base64 (змінна CLIENTS_KEY_B64 у compose). Застосунки лише в образі; на сайт клієнта їх
# ставить SITE_APPS (deploy/bootstrap.sh) або адмінка BeeOne Cloud. Без CLIENT_APPS образ без доробок.
ARG CLIENT_APPS=""
ARG CLIENTS_REPO=git@github.com:OlexandrDevelop/beeone-clients.git
ARG CLIENTS_REF=main
RUN --mount=type=secret,id=clients_key,uid=1000,required=false \
    if [ -n "$CLIENT_APPS" ]; then \
        [ -s /run/secrets/clients_key ] || { echo "CLIENT_APPS needs the build secret clients_key (CLIENTS_KEY_B64)" >&2; exit 1; }; \
        base64 -d /run/secrets/clients_key > /tmp/clients_key && chmod 600 /tmp/clients_key && \
        GIT_SSH_COMMAND="ssh -i /tmp/clients_key -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/tmp/known_hosts" \
            git clone -q --depth 1 --branch "$CLIENTS_REF" "$CLIENTS_REPO" /tmp/beeone-clients && \
        rm -f /tmp/clients_key /tmp/known_hosts && \
        git -C /tmp/beeone-clients log -1 --format='%h %s' > /home/frappe/CLIENTS_VERSION && \
        for a in $CLIENT_APPS; do \
            [ -f "/tmp/beeone-clients/apps/$a/$a/hooks.py" ] || { echo "no client app $a" >&2; exit 1; }; \
            cp -r "/tmp/beeone-clients/apps/$a" "apps/$a" && ./env/bin/pip install -q -e "apps/$a" && echo "$a" >> sites/apps.txt || exit 1; \
        done && rm -rf /tmp/beeone-clients; \
    fi
RUN bench build --apps "$(grep -v '^frappe$' sites/apps.txt | grep . | paste -sd,)" && \
    cp sites/apps.txt /home/frappe/image-apps.txt && \
    ./env/bin/python -c "import shutil; shutil.copytree('sites/assets', '/home/frappe/image-assets', ignore=shutil.ignore_patterns('node_modules'))" && \
    ./env/bin/python -c "import beeone_app; print(beeone_app.__version__)" > /home/frappe/BEEONE_VERSION
COPY --chown=frappe:frappe deploy/bootstrap.sh /home/frappe/bootstrap.sh
# BeeOne Cloud: the volume of the client apps (deploy/clients) takes its owner from this directory
RUN mkdir -p /home/frappe/client-apps/py /home/frappe/backups
ARG BEEONE_VERSION=dev
LABEL org.opencontainers.image.title="BeeOne" org.opencontainers.image.version="${BEEONE_VERSION}" \
      org.opencontainers.image.source="https://github.com/OlexandrDevelop/beeone"
EXPOSE 8000 9000
CMD ["/home/frappe/frappe-bench/env/bin/gunicorn", "--chdir=/home/frappe/frappe-bench/sites", "--bind=0.0.0.0:8000", "--workers=8", "--threads=4", "--worker-class=gthread", "--timeout=120", "frappe.app:application"]
