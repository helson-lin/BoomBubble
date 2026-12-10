# 用户与登录身份架构

用户资料、密码凭证和第三方登录身份必须分开存储：

- `users`：平台用户资料、账号状态和权限，包括用户名、主邮箱、展示名、头像、邮箱验证时间和最近登录时间。
- `user_password_credentials`：一对一的密码哈希。没有密码的 OAuth 用户不需要该记录。
- `user_identities`：Google、GitHub 等外部身份，一个用户可以绑定多个外部身份。

## 外部身份主键

外部账号只能使用服务商提供的稳定主体 ID 关联：

- Google：使用已验证 ID Token 的 `sub`，不能使用邮箱作为身份主键。
- GitHub：使用 `/user` 返回的数字 `id`，以字符串形式写入 `provider_subject`。
- 数据库通过 `(provider, provider_subject)` 唯一约束防止同一外部账号绑定到多个平台用户。

服务商邮箱、用户名和头像只是可更新的资料快照，不参与身份匹配。即使第三方返回已验证邮箱，也不能在未登录状态下仅凭邮箱自动合并现有账号。

## 注册与绑定边界

- 新 OAuth 注册应在同一事务中创建 `users` 和 `user_identities`。
- 绑定到现有账号必须要求用户已登录，并重新验证当前登录方式或完成一次短期绑定挑战。
- OAuth 回调必须验证 `state`；Google OIDC 还必须验证签名、`iss`、`aud`、`exp` 和 `nonce`。
- GitHub 私有邮箱需要明确申请最小必要的邮箱读取权限，并优先选择已验证的主邮箱。
- `user_identities` 不存 OAuth access token 或 refresh token。未来确有调用服务商 API 的需求时，应放入单独的加密令牌表，并记录权限范围和过期时间。

参考：[Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect)、[GitHub OAuth Apps](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps)、[GitHub Users API](https://docs.github.com/en/rest/users/users)。
