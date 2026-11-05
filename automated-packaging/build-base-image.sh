#!/bin/bash
# Fetch the MoveApps template R environment and build the shared default image.
# Run this once; re-run only when the template renv.lock or Dockerfile.base changes.
#
# Usage:
#   bash build-base-image.sh [--tag TAG] [--push]
#   bash build-base-image.sh --check    # only the template checks below, no build
#
# Defaults:
#   --tag  moveapps-r-base:latest
#
# Publishing a new version - always a new tag, never re-push one (--push refuses an existing tag;
# then bump DEFAULT_IMAGE in packager.py to the printed <tag>@<digest>):
#   bash build-base-image.sh --tag ghcr.io/distr0hopper/moveapps-r-base:<next-tag> --push
set -e

IMAGE_TAG="moveapps-r-base:latest"
PUSH=false
CHECK_ONLY=false
TEMPLATE_REPO="movestore/Template_R_Function_App"
# Pinned, so a rebuild restores the same R environment: master moves on (since 2026-09 it expects
# R 4.6.1, while Dockerfile.base is on R 4.5.1). This is the commit moveapps-r-wrapper:r4.5.1-1 was built from
# (moveapps 1.0.1); moving to a newer one is a change of the R environment and gets its own tag.
TEMPLATE_REF="9e0fe7439310b23500f1528db291a82c20135ffe"

while [[ $# -gt 0 ]]; do
    case $1 in
        --tag)  IMAGE_TAG="$2"; shift 2 ;;
        --push) PUSH=true;        shift ;;
        --check) CHECK_ONLY=true; shift ;;
        *) echo "Unknown option: $1"; exit 1 ;;
    esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGER_PY="$SCRIPT_DIR/moveapps_cwl_packager/packager.py"
DOCKERFILE_BASE="$SCRIPT_DIR/Dockerfile.base"

# Only a notice: moving TEMPLATE_REF is a deliberate update (new tag, evaluation run again), so a
# newer master never changes the build by itself
echo "==> Checking whether the template has moved on since TEMPLATE_REF..."
if master="$(git ls-remote "https://github.com/${TEMPLATE_REPO}.git" refs/heads/master 2>/dev/null | cut -f1)" \
    && [[ -n "$master" ]]; then
    if [[ "$master" == "$TEMPLATE_REF" ]]; then
        echo "    TEMPLATE_REF is the template's master."
    else
        echo "NOTICE: the template's master (${master:0:7}) is newer than TEMPLATE_REF (${TEMPLATE_REF:0:7})."
        echo "        Building the pinned commit. Changes: https://github.com/${TEMPLATE_REPO}/compare/${TEMPLATE_REF}...master"
    fi
else
    echo "NOTICE: could not reach github.com/${TEMPLATE_REPO} to compare TEMPLATE_REF with master."
fi

BUILD_CTX="$(mktemp -d)"
trap 'rm -rf "$BUILD_CTX"' EXIT

echo "==> Fetching template R environment from github.com/${TEMPLATE_REPO}@${TEMPLATE_REF} ..."

fetch_file() {
    local path="$1"
    local dest="$BUILD_CTX/$path"
    mkdir -p "$(dirname "$dest")"
    curl -fsSL \
        "https://raw.githubusercontent.com/${TEMPLATE_REPO}/${TEMPLATE_REF}/${path}" \
        -o "$dest"
}

fetch_file "renv.lock"
fetch_file "renv/activate.R"
fetch_file "renv/settings.dcf"

# renv.lock is made for one R version; restored on another, packages may not build or behave
# differently, so the R of the base image in Dockerfile.base must be the one the lock names
lock_r="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["R"]["Version"])' "$BUILD_CTX/renv.lock")"
image_r="$(sed -n 's|^FROM rocker/geospatial:\(.*\)$|\1|p' "$DOCKERFILE_BASE")"
if [[ "$lock_r" != "$image_r" ]]; then
    echo "ERROR: the template's renv.lock at ${TEMPLATE_REF:0:7} is for R ${lock_r}, but Dockerfile.base builds on"
    echo "       rocker/geospatial:${image_r:-?}. Move both together."
    exit 1
fi
echo "    renv.lock and Dockerfile.base agree on R ${lock_r}."

if $CHECK_ONLY; then
    exit 0
fi

# Published CWL files reference the tag, so a pushed tag must never change. Checked before the
# long build; anything other than "not found" (network, auth) aborts rather than risk an overwrite.
if $PUSH; then
    echo "==> Checking that ${IMAGE_TAG} is not published yet..."
    if lookup="$(docker buildx imagetools inspect "$IMAGE_TAG" 2>&1)"; then
        echo "ERROR: ${IMAGE_TAG} already exists in the registry. Published tags are never re-pushed;"
        echo "       use a new tag (e.g. bump the -N suffix)."
        exit 1
    elif ! grep -q "not found" <<<"$lookup"; then
        echo "ERROR: could not check whether ${IMAGE_TAG} exists:"
        echo "$lookup"
        exit 1
    fi
fi

# The template repo has no .Rprofile; create an empty one so the Dockerfile COPY succeeds
touch "$BUILD_CTX/.Rprofile"

cp "$SCRIPT_DIR/Dockerfile.base" "$BUILD_CTX/Dockerfile"

echo ""
echo "==> Building default image (${IMAGE_TAG})..."
docker build --platform linux/amd64 \
    -t "$IMAGE_TAG" \
    -f "$BUILD_CTX/Dockerfile" \
    "$BUILD_CTX"

if $PUSH; then
    echo ""
    echo "==> Pushing image..."
    docker push "$IMAGE_TAG"
fi

echo ""
echo "Done."
echo "  Default image : $IMAGE_TAG"
echo ""
if $PUSH; then
    # the digest of the pushed index; FROM <tag>@<digest> builds on exactly this, the tag is only a label
    digest="$(docker buildx imagetools inspect "$IMAGE_TAG" | sed -n 's/^Digest: *//p')"
    current="$(sed -n 's/^DEFAULT_IMAGE = "\(.*\)"$/\1/p' "$PACKAGER_PY")"
    echo "Next: make it the default for newly packaged tools. In"
    echo "  moveapps_cwl_packager/packager.py"
    echo "set"
    echo "  DEFAULT_IMAGE = \"$IMAGE_TAG@$digest\""
    echo "(currently: ${current:-not found}), rebuild the packaging service"
    echo "(docker compose up -d --build packaging-service) and commit."
    echo "Already published tools keep the image they were packaged with."
else
    echo "Now package apps with:"
    echo "  moveapps-cwl-package <url> --default-image $IMAGE_TAG"
fi
