#!/bin/bash
# Install ~/bin/kubectl, which answers `kubectl get namespaces` (as JSON) with the namespaces we may use,
# because RBAC forbids listing namespaces. Every other call goes to the real kubectl.
mkdir -p ~/bin
cat > ~/bin/kubectl <<'EOF'
#!/bin/bash
REAL_KUBECTL="${REAL_KUBECTL:-/usr/local/bin/kubectl}"

case "$*" in
  "get namespaces" | "get namespace" | "get ns" | \
  "get namespaces -o json" | "get namespace -o json" | "get ns -o json" | \
  "get namespaces --output=json" | "get namespace --output=json" | "get ns --output=json")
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
    ;;
esac

exec "$REAL_KUBECTL" "$@"
EOF
chmod +x ~/bin/kubectl
