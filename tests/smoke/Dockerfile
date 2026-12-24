ARG ERPNEXT_IMAGE=frappe/erpnext:v15.129.3
FROM ${ERPNEXT_IMAGE}

WORKDIR /home/frappe/frappe-bench

COPY --chown=frappe:0 LICENSE README.md pyproject.toml /tmp/weft-mpesa-for-erpnext/
COPY --chown=frappe:0 weft_mpesa /tmp/weft-mpesa-for-erpnext/weft_mpesa

# Give Bench a Git source with the same repository slug as the real remote.
RUN git -C /tmp/weft-mpesa-for-erpnext init -b main \
    && git -C /tmp/weft-mpesa-for-erpnext add LICENSE README.md pyproject.toml weft_mpesa \
    && git -C /tmp/weft-mpesa-for-erpnext -c user.name=Smoke -c user.email=smoke@example.invalid commit -m scaffold \
    && bench get-app --skip-assets /tmp/weft-mpesa-for-erpnext

COPY --chown=frappe:0 tests/smoke/check-site.sh /home/frappe/check-site.sh
COPY --chown=frappe:0 tests/smoke/test-app.sh /home/frappe/test-app.sh
COPY --chown=frappe:0 tests/smoke/receipt_race.py /home/frappe/receipt_race.py
COPY --chown=frappe:0 tests/smoke/callback_http.py /home/frappe/callback_http.py
