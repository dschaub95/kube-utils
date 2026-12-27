# kube-utils

Some utility files to develop on a Kubernetes cluster.

## Prepare Docker image and push to Dockerhub

Here we only build using the `docker/default/Dockerfile` (suitable for Kubernetes cluster). Change the username, repo, and tag inside the Dockerfile or via build args as shown below:

```bash
docker login
docker build -t human0815/cuda-conda:12.8.1-v4 docker/default
docker push human0815/cuda-conda:12.8.1-v4
```

You need to customize the build command with build args, the first two are important if your are building from the official work network (not all others shown, see Dockerfile):

```bash
docker build -t human0815/cuda-conda:12.8.1-v4 --build-arg http_proxy=http://proxy1.zmnh.uni-hamburg.de:8888 --build-arg https_proxy=http://proxy1.zmnh.uni-hamburg.de:8888 --build-arg CONDA_PATH=/path/to/desired/conda/env/location
```

If necessary, you can tag your image using this command:

```bash
docker tag human0815/repo-name:latest human0815/repo-name:new
docker rmi human0815/repo-name:latest
```

## Build and push via GitHub Actions

The workflow [`.github/workflows/docker.yml`](.github/workflows/docker.yml) builds `docker/default` and pushes `human0815/cuda-conda:latest` to Docker Hub. It is triggered manually: open the repository on GitHub, go to **Actions**, select the **docker** workflow, then **Run workflow**. Configure a repository secret **`DOCKERHUB_TOKEN`** (Docker Hub access token) under **Settings → Secrets and variables → Actions**.

## Create Statefulset in Kubernetes

To create a statefulset run (you need to adapt the mount paths in the file, according to your username etc.):

**Make sure to replace all mentions of darius and dschaub inside the file!**

The small and A100 workspaces mount the shared volumes read-only. Only the `dschaub` folders are writable; writes elsewhere on the shares fail with "Read-only file system".

```bash
kubectl apply -f ./kube/latest/statefulset_small.yaml
```

### CPU workspace with restricted PVC access

[`kube/latest/statefulset_cpu.yaml`](kube/latest/statefulset_cpu.yaml) creates a CPU workspace in `imsb` with requests and limits of 16 CPU equivalents and 32 GiB RAM, without requesting a GPU. It uses the `human0815/cuda-conda:latest` image, which ships Codex CLI, Claude Code, Cursor CLI, Antigravity CLI, and T3 Code. The container runs the image's `workspace-start` entrypoint. It updates the CLIs without blocking startup on failures, then supervises `t3 serve` on `127.0.0.1:3773`.

The existing `pvc-deltabonn-6` claim must exist in `imsb`, with a `dschaub` directory accessible to UID `2856` and GID `1735`. The namespace's admission policy requires `nodeSelector.env: imsb`. Only that directory is mounted, using Kubernetes [`subPath`](https://kubernetes.io/docs/concepts/storage/volumes/#using-subpath), at `/deltabonn6/dschaub`, `/deltabonn-6/dschaub`, and `/epyc/projects/dschaub`. The PVC root and other PVCs are not mounted. [Privilege escalation is disabled](https://kubernetes.io/docs/tasks/configure-pod-container/security-context/), capabilities are dropped, and no service-account token is mounted.

The workspace is designed to stay up:

- `updateStrategy: OnDelete`: re-applying the manifest never restarts a running pod. Delete the pod to roll out changes.
- A watchdog restarts T3 after three failed health checks. If the supervisor itself fails, the container stays up so you can still `exec` into it.
- Readiness waits only for an HTTP response from T3.
- `TAILSCALE_STATE_DIR` (`/epyc/projects/dschaub/.tailscale-cpu`) on the PVC makes `workspace-start` run `tailscaled` in userspace mode and keeps its login and `tailscale serve` config across restarts. Log in once with `tailscale up` inside the pod.
- `T3_STATE_DIR` (`/epyc/projects/dschaub/.t3-cpu`) on the PVC holds the T3 version, its runtime, and periodic snapshots of T3's userdata and of `~/.claude`, `~/.claude.json`, `~/.codex`, `~/.cursor`, `~/.config/cursor` and `~/.gemini` (agent transcripts and logins, without caches). They are restored when the container is recreated. A 120 s grace period lets the final snapshot finish.

```bash
kubectl apply -f ./kube/latest/statefulset_cpu.yaml
kubectl -n imsb delete pod statefulset-darius-cpu-0   # only to roll out a changed spec
kubectl -n imsb wait --for=condition=Ready pod/statefulset-darius-cpu-0 --timeout=10m
kubectl -n imsb exec -it statefulset-darius-cpu-0 -- /bin/bash
```

This restricts filesystem access to mounted PVC data. It is not an absolute guarantee against container or kernel vulnerabilities, pre-existing hard links to files elsewhere on the PVC, or independent access to network storage services.

### Local scratch and sandbox checks

Use a private directory under `/tmp` for disposable builds. From the project root on NFS, copy the files you need without requesting owner, group or permission preservation:

```bash
scratch=$(mktemp -d /tmp/build.XXXXXXXX) && rsync -rlt --exclude=.git/ ./ "$scratch/"
```

A T3 server restart leaves the container running. Recreating the container clears its local scratch files. Keep checkpoints and results on the PVC and avoid saving paths into `/tmp` in scripts that need to survive a rollout.

At startup, `workspace-start` runs a five-second Bubblewrap check. If it fails, check the container logs for the error and ask the cluster administrator to verify user namespace support and runtime restrictions. The workspace still starts with the existing security settings.

### Updating the workspaces

The small, A100 and CPU workspaces all run `workspace-start` with their own `T3_STATE_DIR` (`.t3-small`, `.t3-a100`, `.t3-cpu`).

T3 launches its peer lookup helper through its own executable path. On Oracle UEK, starting T3 through `ld.so` makes that path point to the loader and peer linking fails with `EAI_AGAIN`. If the kernel rejects the original executable, startup and updates prepare a `t3-uek` copy beside it with a smaller ELF note visible to the kernel. The original stays intact. The launcher switches only after the selected executable passes `--version`.

To update T3 Code in all of them without restarting the pods, run the script below. It installs the latest release, or the version you pass, keeps it across restarts, and rolls a pod back if the new server isn't healthy.

```bash
./kube/update-t3.sh          # or ./kube/update-t3.sh 0.1.18
```

The agent CLIs update themselves each time a pod starts. To roll out a changed manifest or a new image, apply it and delete the pod. T3 threads and agent sessions continue after the restart, from the snapshot taken at shutdown:

```bash
kubectl apply -f ./kube/latest/statefulset_small.yaml
kubectl -n imsb delete pod statefulset-darius-small-0
```
