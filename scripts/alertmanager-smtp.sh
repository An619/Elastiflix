#!/usr/bin/env bash
# Create the two Secrets Alertmanager needs, and nothing else.
#
#   alertmanager-config  - alertmanager.yaml, the routing and receiver tree
#   alertmanager-smtp    - the SMTP password, mounted as a file
#
# kubernetes/argocd-monitoring.yaml sets `useExistingSecret: true` and
# `configSecret: alertmanager-config`, so the kube-prometheus-stack chart
# creates neither of these. Alertmanager will not start without them. That is
# deliberate: the SMTP host, sender, recipient and password are personal or
# secret, and this repository is public.
#
# Usage:
#   export ALERTMANAGER_SMTP_HOST=smtp.gmail.com:587
#   export ALERTMANAGER_SMTP_FROM=you@gmail.com
#   export ALERTMANAGER_SMTP_USERNAME=you@gmail.com
#   export ALERTMANAGER_SMTP_TO=you@gmail.com
#   read -rs ALERTMANAGER_SMTP_PASSWORD && export ALERTMANAGER_SMTP_PASSWORD
#   ./scripts/alertmanager-smtp.sh
#
# Optional:
#   ALERTMANAGER_SMTP_REQUIRE_TLS=false   for a plain-text relay
#
# For Gmail, the password is an App Password (16 characters, no spaces), not
# the account password. It requires 2-Step Verification first. Any SMTP relay
# that accepts STARTTLS on 587 works the same way.
#
# The local Mailpit inbox in kubernetes/monitoring/mailpit.yaml speaks plain
# SMTP on 1025 with no STARTTLS, so it needs:
#   ALERTMANAGER_SMTP_REQUIRE_TLS=false
# Leave the default true for any real relay; Gmail, SendGrid and SES all
# require TLS and will refuse an unencrypted session.
#
# The script is idempotent: re-running updates both Secrets in place. It does
# not print the password, and it does not write it to disk.

set -euo pipefail

NS="${ALERTMANAGER_NAMESPACE:-monitoring}"

for var in ALERTMANAGER_SMTP_HOST ALERTMANAGER_SMTP_FROM \
           ALERTMANAGER_SMTP_TO; do
  if [[ -z "${!var:-}" ]]; then
    echo "error: ${var} is not set" >&2
    echo "       see the usage block at the top of this script" >&2
    exit 1
  fi
done

# A relay that needs no authentication - a local Mailpit, or any SMTP server
# that accepts unauthenticated mail from inside the cluster - has no password
# to supply. Requiring one would make the no-signup path impossible, so the
# password is only demanded when a username was given.
AUTH_HEADER=""
if [[ -n "${ALERTMANAGER_SMTP_PASSWORD:-}" ]]; then
  # printf, not a literal \n: inside a quoted heredoc a backslash-n stays a
  # backslash and n, which produces a broken YAML line rather than a new one.
  AUTH_HEADER=$(printf '  smtp_auth_username: "%s"\n  smtp_auth_password_file: /etc/alertmanager/secrets/alertmanager-smtp/smtp-password\n' \
    "${ALERTMANAGER_SMTP_USERNAME}")
  # Command substitution strips every trailing newline, so the separator has to
  # be appended afterwards or the next heredoc line joins this one.
  AUTH_HEADER="${AUTH_HEADER}"$'\n'
elif [[ -n "${ALERTMANAGER_SMTP_USERNAME:-}" ]]; then
  echo "error: ALERTMANAGER_SMTP_USERNAME is set but ALERTMANAGER_SMTP_PASSWORD is empty" >&2
  echo "       a username without a password is always a mistake, not a choice" >&2
  exit 1
fi

if [[ -n "${ALERTMANAGER_SMTP_PASSWORD:-}" ]]; then
  echo "🔐 Writing Secret/${NS}/alertmanager-smtp"
  kubectl create secret generic alertmanager-smtp -n "$NS" \
    --from-literal=smtp-password="${ALERTMANAGER_SMTP_PASSWORD}" \
    --dry-run=client -o yaml | kubectl apply -f -
else
  # kubernetes/argocd-monitoring.yaml mounts this Secret unconditionally via
  # alertmanagerSpec.secrets. A StatefulSet whose named Secret does not exist
  # never schedules - the pod sits in ContainerCreating forever, which looks
  # like an image problem rather than a missing volume. So an unauthenticated
  # relay still gets the Secret, just with an empty value. Alertmanager never
  # reads the file because the generated config has no smtp_auth_password_file.
  echo "🔐 Writing Secret/${NS}/alertmanager-smtp (empty - relay takes no auth)"
  kubectl create secret generic alertmanager-smtp -n "$NS" \
    --from-literal=smtp-password="" \
    --dry-run=client -o yaml | kubectl apply -f -
fi

# The routing tree. Two facts drive it:
#
#   1. Every alert this repository defines starts with `Elastiflix`. That is a
#      more reliable selector than the namespace, because
#      ElastiflixBackendMetricsMissing is produced by absent() and carries no
#      namespace label at all. Routing on namespace alone silently drops it.
#   2. On Minikube, etcd, scheduler and controller-manager are not exposed to
#      Prometheus, so their alerts fire permanently. Seven of the twelve alerts
#      in a healthy local cluster are that noise. They fall through to a null
#      receiver rather than into a mailbox that would then be ignored.
#
# The four inhibit_rules and the templates path are the kube-prometheus-stack
# defaults. They are reproduced here because this Secret replaces the chart's
# own configuration entirely; omitting them would re-enable info-level noise
# and break the InfoInhibitor chain.
read -r -d '' AM_CONFIG <<EOF || true
global:
  resolve_timeout: 5m
  smtp_smarthost: "${ALERTMANAGER_SMTP_HOST}"
  smtp_from: "${ALERTMANAGER_SMTP_FROM}"
${AUTH_HEADER}  smtp_require_tls: ${ALERTMANAGER_SMTP_REQUIRE_TLS:-true}

route:
  receiver: "null"
  group_by: ["alertname", "namespace"]
  group_wait: 30s
  group_interval: 5m
  repeat_interval: 4h
  routes:
    - receiver: email
      matchers:
        - alertname =~ "Elastiflix.+"
    - receiver: email
      matchers:
        - namespace = "elastiflix"
    - receiver: "null"
      matchers:
        - alertname = "Watchdog"

receivers:
  - name: "null"
  - name: email
    email_configs:
      - to: "${ALERTMANAGER_SMTP_TO}"
        send_resolved: true

inhibit_rules:
  - source_matchers: ["severity = critical"]
    target_matchers: ["severity =~ warning|info"]
    equal: ["namespace", "alertname"]
  - source_matchers: ["severity = warning"]
    target_matchers: ["severity = info"]
    equal: ["namespace", "alertname"]
  - source_matchers: ["alertname = InfoInhibitor"]
    target_matchers: ["severity = info"]
    equal: ["namespace"]
  - target_matchers: ["alertname = InfoInhibitor"]

templates:
  - "/etc/alertmanager/config/*.tmpl"
EOF

echo "📝 Writing Secret/${NS}/alertmanager-config"
kubectl create secret generic alertmanager-config -n "$NS" \
  --from-literal=alertmanager.yaml="${AM_CONFIG}" \
  --dry-run=client -o yaml | kubectl apply -f -

echo ""
echo "✅ Both Secrets are in place."
echo "   Password was not echoed and was not stored on disk."
echo ""
echo "   Next: restart Alertmanager so it loads the new configuration."
echo "     kubectl -n ${NS} rollout restart statefulset/alertmanager-monitoring-kube-prometheus-alertmanager"
echo ""
echo "   Then confirm it accepted the config:"
echo "     kubectl -n ${NS} get pod -l app.kubernetes.io/name=alertmanager"
echo "     kubectl -n ${NS} logs -l app.kubernetes.io/name=alertmanager --tail=20"
