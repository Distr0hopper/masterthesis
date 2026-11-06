#!/bin/bash
# Fetch the MoveApps template R environment and build the shared default image.
# Run this once; re-run only when TEMPLATE_VERSION or Dockerfile.base changes. The rocker/geospatial
# version comes from the template's Dockerfile at TEMPLATE_VERSION, so moving it moves R too.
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
# A release tag of the template, so a rebuild restores the same R environment: master moves on
# (since v4.0.2 it expects R 4.6.1). v4.0.0 (R 4.5.1, moveapps 1.0.1) has the same renv files and
# Dockerfile as commit 9e0fe74, which moveapps-r-wrapper:r4.5.1-1 and moveapps-r-base:r4.5.1-2 were
# built from. Moving to a newer release is a change of the R environment and gets its own tag.
TEMPLATE_VERSION="v4.0.0"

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

# Only a notice: moving TEMPLATE_VERSION is a deliberate update (new tag, evaluation run again), so
# a newer release never changes the build by itself
echo "==> Checking whether the template has a newer release than ${TEMPLATE_VERSION}..."
if latest="$(git ls-remote --tags --refs --sort=-version:refname "https://github.com/${TEMPLATE_REPO}.git" 'v*' 2>/dev/null \
        | head -1 | sed 's|.*refs/tags/||')" && [[ -n "$latest" ]]; then
    if [[ "$latest" == "$TEMPLATE_VERSION" ]]; then
        echo "    ${TEMPLATE_VERSION} is the template's latest release."
    else
        echo "NOTICE: the template has a newer release (${latest}) than TEMPLATE_VERSION (${TEMPLATE_VERSION})."
        echo "        Building ${TEMPLATE_VERSION}. Changes: https://github.com/${TEMPLATE_REPO}/compare/${TEMPLATE_VERSION}...${latest}"
    fi
else
    echo "NOTICE: could not reach github.com/${TEMPLATE_REPO} to look up its releases."
fi

BUILD_CTX="$(mktemp -d)"
trap 'rm -rf "$BUILD_CTX"' EXIT

echo "==> Fetching template R environment from github.com/${TEMPLATE_REPO}@${TEMPLATE_VERSION} ..."

fetch_file() {
    local path="$1"
    local dest="$BUILD_CTX/$path"
    mkdir -p "$(dirname "$dest")"
    curl -fsSL \
        "https://raw.githubusercontent.com/${TEMPLATE_REPO}/${TEMPLATE_VERSION}/${path}" \
        -o "$dest"
}

fetch_file "renv.lock"
fetch_file "renv/activate.R"
fetch_file "renv/settings.dcf"

# The rocker version is the template's (FROM in its Dockerfile), so TEMPLATE_VERSION is the only place
# that sets it. renv.lock is made for one R version; restored on another, packages may not build or
# behave differently, so the template must not contradict itself.
fetch_file "Dockerfile"
rocker_tag="$(sed -n 's|^FROM rocker/geospatial:\([^ ]*\).*$|\1|p' "$BUILD_CTX/Dockerfile")"
lock_r="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["R"]["Version"])' "$BUILD_CTX/renv.lock")"
if [[ -z "$rocker_tag" ]]; then
    echo "ERROR: the template's Dockerfile at ${TEMPLATE_VERSION} does not build on rocker/geospatial."
    exit 1
fi
if [[ "$lock_r" != "$rocker_tag" ]]; then
    echo "ERROR: at ${TEMPLATE_VERSION} the template's Dockerfile builds on rocker/geospatial:${rocker_tag},"
    echo "       but its renv.lock is for R ${lock_r}."
    exit 1
fi
echo "    Template Dockerfile and renv.lock agree: rocker/geospatial:${rocker_tag}, R ${lock_r}."

if $CHECK_ONLY; then
    exit 0
fi

# Published CWL files reference the image by digest, so a re-push would not change them, but a tag
# still names exactly one R environment, so a pushed tag is never reused. Checked before the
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

# replaces the template's Dockerfile, which was only read for its rocker version
cp "$SCRIPT_DIR/Dockerfile.base" "$BUILD_CTX/Dockerfile"

echo ""
echo "==> Building default image (${IMAGE_TAG})..."
docker build --platform linux/amd64 \
    --build-arg ROCKER_TAG="$rocker_tag" \
    --build-arg TEMPLATE_VERSION="$TEMPLATE_VERSION" \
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
