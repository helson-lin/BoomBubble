import { useState, type FormEvent } from "react"
import { LockKeyhole, UserRound } from "lucide-react"
import { useNavigate } from "react-router-dom"
import { Turnstile } from "../components/turnstile"
import { Alert } from "../components/ui/alert"
import { Avatar, AvatarFallback } from "../components/ui/avatar"
import { Button } from "../components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../components/ui/card"
import { Input } from "../components/ui/input"
import { Label } from "../components/ui/label"
import { authApi } from "../api/client"

export function LoginPage() {
  const navigate = useNavigate(); const [isPending, setPending] = useState(false); const [error, setError] = useState<string>(); const [turnstileToken, setTurnstileToken] = useState(""); const [turnstileResetSignal, setTurnstileResetSignal] = useState(0)
  const submit = async (event: FormEvent<HTMLFormElement>) => { event.preventDefault(); const values = new FormData(event.currentTarget); setError(undefined); setPending(true); try { const result = await authApi.login(String(values.get("username") || "").trim(), String(values.get("password") || ""), turnstileToken || undefined); if (result.user.role !== "admin") throw new Error("仅管理员可进入管理端"); navigate("/users", { replace: true }) } catch (cause) { setError(cause instanceof Error ? cause.message : "登录失败"); setTurnstileToken(""); setTurnstileResetSignal((value) => value + 1) } finally { setPending(false) } }
  return <main className="login-page"><Card className="login-card"><CardHeader className="login-brand"><div className="login-brand-row"><Avatar className="brand-avatar"><AvatarFallback>B</AvatarFallback></Avatar><div><CardTitle>BoomBuble</CardTitle><CardDescription>管理控制台</CardDescription></div></div></CardHeader><CardContent><form onSubmit={submit} className="login-form"><div className="form-field"><Label htmlFor="username">用户名或邮箱</Label><div className="input-with-icon"><UserRound size={16} aria-hidden /><Input id="username" name="username" placeholder="管理员用户名或邮箱" autoComplete="username" required /></div></div><div className="form-field"><Label htmlFor="password">密码</Label><div className="input-with-icon"><LockKeyhole size={16} aria-hidden /><Input id="password" name="password" type="password" placeholder="管理员密码" autoComplete="current-password" required /></div></div><Turnstile onToken={setTurnstileToken} resetSignal={turnstileResetSignal} />{error && <Alert variant="destructive" className="login-error">{error}</Alert>}<Button type="submit" className="login-submit" disabled={isPending}>{isPending ? "登录中…" : "登录管理端"}</Button></form></CardContent></Card></main>
}
