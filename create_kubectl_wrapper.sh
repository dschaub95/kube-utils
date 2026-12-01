#!/bin/bash
# Install ~/bin/kubectl, which answers `kubectl get namespaces` (as JSON) with the namespaces we may use,
# because RBAC forbids listing namespaces. Every other call goes to the real kubectl.
mkdir -p ~/bin
cat > ~/bin/kubectl <<'EOF'
#!/bin/bash
REAL_KUBECTL="${REAL_KUBECTL:-/usr/local/bin/kubectl}"

json_list=false
if [[ "$1" == get && "$2" =~ ^(ns|namespace|namespaces)$ ]]; then
  case "${*:3}" in
    "" | "-o json" | "-ojson" | "-o=json" | "--output json" | "--output=json") json_list=true ;;
  esac
fi
if $json_list; then
  cat <<'JSON'
{
  "apiVersion": "v1",
  "kind": "NamespaceList",
  "items": [
    { "apiVersion": "v1", "kind": "Namespace", "metadata": { "name": "imsb" } },
    { "apiVersion": "v1", "kind": "Namespace", "metadata": { "name": "imsb-a100" } },
    { "apiVersion": "v1", "kind": "Namespace", "metadata": { "name": "rhino" } }
  ]
}
JSON
  exit 0
fi

exec "$REAL_KUBECTL" "$@"
EOF
chmod +x ~/bin/kubectl
