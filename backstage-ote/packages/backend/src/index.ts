import 'dotenv/config';

import { createBackend } from '@backstage/backend-defaults';

const backend = createBackend();

backend.add(import('@backstage/plugin-app-backend'));
backend.add(import('@backstage/plugin-proxy-backend'));

// scaffolder plugin
backend.add(import('@backstage/plugin-scaffolder-backend'));
backend.add(import('@backstage/plugin-scaffolder-backend-module-github'));
backend.add(
  import('@backstage/plugin-scaffolder-backend-module-notifications'),
);

// techdocs plugin
backend.add(import('@backstage/plugin-techdocs-backend'));

// auth plugin
backend.add(import('@backstage/plugin-auth-backend'));
backend.add(import('@backstage/plugin-auth-backend-module-gitlab-provider'));
backend.add(import('@backstage/plugin-auth-backend-module-github-provider'));
import { authProvidersExtensionPoint, createOAuthProviderFactory } from '@backstage/plugin-auth-node';
import { githubAuthenticator } from '@backstage/plugin-auth-backend-module-github-provider';
import { gitlabAuthenticator } from '@backstage/plugin-auth-backend-module-gitlab-provider';
import { createBackendModule } from '@backstage/backend-plugin-api';
import { stringifyEntityRef } from '@backstage/catalog-model';

// Custom Github Auth Provider
export const customGithubAuth = createBackendModule({
    pluginId: 'auth',
    moduleId: 'githubProvider',
    register(reg) {
        reg.registerInit({
            deps: { providers: authProvidersExtensionPoint },
            async init({ providers }) {
                providers.registerProvider({
                    providerId: 'github',
                    factory: createOAuthProviderFactory({
                        authenticator: githubAuthenticator,
                        async signInResolver(info, ctx) {
                           const { profile: { email } } = info;

                           if (!email) {
                            throw new Error('User profile has no email');
                           }

                           const [userId] = email.split('@');

                           const userEntity = stringifyEntityRef({
                            kind: 'User',
                            namespace: 'default',
                            name: userId,
                           })

                           return ctx.issueToken({
                            claims: {
                                sub: userEntity,
                                ent: [userEntity],
                            }
                           })
                        },
                    }),
                });
            },
        });
    },
});
backend.add(customGithubAuth);

// Custom Gitlab Auth Provider
export const customGitlabAuth = createBackendModule({
    pluginId: 'auth',
    moduleId: 'gitlabProvider',
    register(reg) {
        reg.registerInit({
            deps: { providers: authProvidersExtensionPoint },
            async init({ providers }) {
                providers.registerProvider({
                    providerId: 'github',
                    factory: createOAuthProviderFactory({
                        authenticator: gitlabAuthenticator,
                        async signInResolver(info, ctx) {
                           const { profile: { email } } = info;

                           if (!email) {
                            throw new Error('User profile has no email');
                           }

                           const [userId] = email.split('@');

                           const userEntity = stringifyEntityRef({
                            kind: 'User',
                            namespace: 'default',
                            name: userId,
                           })

                           return ctx.issueToken({
                            claims: {
                                sub: userEntity,
                                ent: [userEntity],
                            }
                           })
                        },
                    }),
                });
            },
        });
    },
});
backend.add(customGitlabAuth);

// catalog plugin
backend.add(import('@backstage/plugin-catalog-backend'));
backend.add(
  import('@backstage/plugin-catalog-backend-module-scaffolder-entity-model'),
);

// See https://backstage.io/docs/features/software-catalog/configuration#subscribing-to-catalog-errors
backend.add(import('@backstage/plugin-catalog-backend-module-logs'));

// permission plugin
backend.add(import('@backstage/plugin-permission-backend'));
// See https://backstage.io/docs/permissions/getting-started for how to create your own permission policy
backend.add(
  import('@backstage/plugin-permission-backend-module-allow-all-policy'),
);

// search plugin
backend.add(import('@backstage/plugin-search-backend'));

// search engine
// See https://backstage.io/docs/features/search/search-engines
backend.add(import('@backstage/plugin-search-backend-module-pg'));

// search collators
backend.add(import('@backstage/plugin-search-backend-module-catalog'));
backend.add(import('@backstage/plugin-search-backend-module-techdocs'));

// kubernetes plugin
backend.add(import('@backstage/plugin-kubernetes-backend'));

// notifications and signals plugins
backend.add(import('@backstage/plugin-notifications-backend'));
backend.add(import('@backstage/plugin-signals-backend'));

backend.start();
