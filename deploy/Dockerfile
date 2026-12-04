# syntax=docker/dockerfile:1
# Один образ BeeOne: ядро (core/) і облік (app/) з цього самого репозиторію. Контекст збірки — корінь репозиторію.
FROM frappe/bench@sha256:c035a1de96da6766069a965617440fd2e0220b0702c5ee4fca611b55906c12ed AS build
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
    printf '\n%s\n' beeone_app >> sites/apps.txt && \
    bench build --app beeone_app && \
    ./env/bin/python -c "import shutil; shutil.copytree('sites/assets', '/home/frappe/image-assets', ignore=shutil.ignore_patterns('node_modules'))" && \
    ./env/bin/python -c "import beeone_app; print(beeone_app.__version__)" > /home/frappe/BEEONE_VERSION
COPY --chown=frappe:frappe deploy/bootstrap.sh /home/frappe/bootstrap.sh
ARG BEEONE_VERSION=dev
LABEL org.opencontainers.image.title="BeeOne" org.opencontainers.image.version="${BEEONE_VERSION}" \
      org.opencontainers.image.source="https://github.com/OlexandrDevelop/beeone"
EXPOSE 8000 9000
CMD ["/home/frappe/frappe-bench/env/bin/gunicorn", "--chdir=/home/frappe/frappe-bench/sites", "--bind=0.0.0.0:8000", "--workers=8", "--threads=4", "--worker-class=gthread", "--timeout=120", "frappe.app:application"]
