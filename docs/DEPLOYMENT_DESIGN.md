# Deployment design

```text
iPhone PWA or browser
   │ HTTPS, one operator-managed hostname
   ▼
Pangolin VPS ── SSO, role policy, optional MFA, TLS
   │ existing tunnel established outbound by Newt
   ▼
cherry (homelab Newt) ──────────┐
Other trusted home LAN clients ─┼── HTTP, Wi-Fi IPv4 only
                               ▼
                       Workstation LAN listener
                       /lab/ + bounded dashboard API
                               │
                       private operator interface
                               │
Workstation browser ─── local FastAPI on 127.0.0.1:8765
                               │
                       host-controlled queue and ledger
                         │                       │
              Ollama on 127.0.0.1:11434         │
              fixed local Qwen model            ▼
                                   sandboxed compute via pipes
                                   Jackdaw · PyTorch · CUDA
```

The LAN listener follows one interface and home prefix. It must fail closed on address loss. Prefer a DHCP reservation for workstation Wi-Fi or a name resolved by cherry's local DNS. The external DNS name points to Pangolin, never to home. Newt stays on cherry. There is no need for inbound residential ports, static residential IPv4, wildcard workstation binds or an additional browser login.

The operator chose direct home LAN trust. Restrict the host firewall and application to the home network on the Wi-Fi interface. Remote browsers must reach the Pangolin route. Reject synthetic proxy headers and cross-origin mutations. The LAN surface excludes the legacy catalogue, unrestricted event searches, final submission, file serving outside built assets and any upstream URL selection.

The native gateway, bounded Unix-socket application, responsive dashboard and separate console router are implemented in `src/balatro_lab/gateway.py`, `backend/routers/console.py` and `apps/dashboard/`. Install the LAN user service with `.venv/bin/python scripts/services.py install --component lan`. The script enrolls the active NetworkManager connection and binds its primary IPv4 address. The user creates the Pangolin resource on `cherry`; the external DNS name is not known to this project. Until `public_host` is set in the generated local TOML, the gateway accepts a syntactically valid DNS Host only from the configured Newt peer. Pin the exact hostname and reinstall after resource creation.

## Responsibility boundaries

1. The existing loopback API stays available locally. The remote surface gets a separate application with a positive route list. The operator notebook, chats and digests have their own SQLite records. They cannot rewrite research events. Only evidence from eligible development jobs enters automatic model context.
2. The coordinator alone decides what the scientist may do. It validates the model's output, plans seed splits, runs regression checks and computes the promotion gate. Durable files are published by trusted code using verified bytes. Persistent units use restricted mounts, a clean child environment, resource limits and restart supervision.
3. The heavy simulator, training, checkpoint deserialization and regression processes run natively in per-process Linux namespaces using the installed bubblewrap utility. They receive only a bounded job configuration and selected inputs and have no host network or writable ledger mount. A namespaced numeric UID is not a separate host login. OS-level tests must distinguish the two.
4. Ollama remains a separate service. Its daemon is part of the trust boundary. No arbitrary shell, HTTP tools or credential access are exposed to the language model. Model explanations are always opinions. A compromise of the daemon itself must be assessed separately.

## Verification plan

Take an off-tree snapshot and retain its digests. Exercise valid and invalid policies, negative OS probes from inside the compute sandbox, CUDA, local inference, seeded games, interrupted training, worker and web restarts. Verify actual listeners, gateway origin and path filters, and mobile interaction. Check the prior ledger prefix and file digests afterwards. Mark Newt, public TLS, session enforcement and on-device checks pending without the corresponding live access.
