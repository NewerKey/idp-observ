# ========================================================
# STAGE 1: Build the App
# ========================================================
FROM node:22-bookworm-slim AS build

# Install build tools needed for node-gyp and native modules
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    apt-get update && \
    apt-get install -y --no-install-recommends python3 g++ build-essential && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy the dependency definitions
COPY package.json yarn.lock .yarnrc.yml backstage.json ./
COPY .yarn ./.yarn
COPY packages packages

# Install ALL dependencies (including devDependencies for building)
RUN --mount=type=cache,target=/home/node/.cache/yarn,sharing=locked,uid=1000,gid=1000 \
    yarn install --immutable --network-timeout 600000

# Copy the rest of the source code
COPY . .

# Build the TypeScript code and the Backend bundle
RUN yarn tsc
RUN yarn --cwd packages/app build

RUN yarn --cwd packages/backend build

# ========================================================
# STAGE 2: The Runner (Production Image)
# ========================================================
FROM node:22-bookworm-slim

# Set Python interpreter for `node-gyp` to use
ENV PYTHON=/usr/bin/python3

# Install runtime dependencies (python/make for sqlite/isolate-vm rebuilds)
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    apt-get update && \
    apt-get install -y --no-install-recommends python3 g++ build-essential libsqlite3-dev && \
    rm -rf /var/lib/apt/lists/*

USER node
WORKDIR /app

# Copy Yarn setup
COPY --chown=node:node .yarn ./.yarn
COPY --chown=node:node .yarnrc.yml ./

# ENV Setup
ENV NODE_ENV=production
ENV NODE_OPTIONS="--no-node-snapshot"

# 1. Copy the built bundle from the 'build' stage
COPY --from=build --chown=node:node /app/packages/backend/dist/bundle.tar.gz .
COPY --from=build --chown=node:node /app/app-config*.yaml ./

# 2. Extract the bundle
RUN tar xzf bundle.tar.gz && rm bundle.tar.gz

# 3. Install ONLY production dependencies
RUN --mount=type=cache,target=/home/node/.cache/yarn,sharing=locked,uid=1000,gid=1000 \
    yarn workspaces focus --all --production

# 4. Command to run
# We load the base config AND the docker config
CMD ["node", "packages/backend", "--config", "app-config.yaml", "--config", "app-config.docker.yaml"]