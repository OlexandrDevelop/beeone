# syntax=docker/dockerfile:1
FROM frappe/bench@sha256:c035a1de96da6766069a965617440fd2e0220b0702c5ee4fca611b55906c12ed AS build
ARG BEEONE_REPOSITORY=https://github.com/OlexandrDevelop/beeone.git
ARG BEEONE_REF=beeone-16
# Cache-bust: the API answer changes whenever the branch head moves, so the bench-init layer is rebuilt then and only then.
ARG BEEONE_HEAD_URL=https://api.github.com/repos/OlexandrDevelop/beeone/commits/${BEEONE_REF}
ADD ${BEEONE_HEAD_URL} /tmp/beeone-head.json
USER frappe
RUN bench init --frappe-path "$BEEONE_REPOSITORY" --frappe-branch "$BEEONE_REF" \
        --no-procfile --no-backups --skip-redis-config-generation /home/frappe/frappe-bench
WORKDIR /home/frappe/frappe-bench
COPY --chown=frappe:frappe . /home/frappe/frappe-bench/apps/beeone_app
RUN ./env/bin/pip install -e apps/beeone_app && \
    printf '\n%s\n' beeone_app >> sites/apps.txt && \
    bench build --app beeone_app && \
    ./env/bin/python -c "import shutil; shutil.copytree('sites/assets', '/home/frappe/image-assets', ignore=shutil.ignore_patterns('node_modules'))"
COPY --chown=frappe:frappe deploy/bootstrap.sh /home/frappe/bootstrap.sh
EXPOSE 8000 9000
CMD ["/home/frappe/frappe-bench/env/bin/gunicorn", "--chdir=/home/frappe/frappe-bench/sites", "--bind=0.0.0.0:8000", "--workers=8", "--threads=4", "--worker-class=gthread", "--timeout=120", "frappe.app:application"]
