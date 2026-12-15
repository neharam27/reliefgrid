import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { Link, Navigate, useSearchParams } from 'react-router'
import { z } from 'zod'
import { useTheme } from '@/app/theme'
import { Button } from '@/components/ui/button'
import { Field, Input } from '@/components/ui/field'
import { api, ApiError, unwrap } from '@/lib/api/client'
import { HOME_FOR, useAuth } from './store'

const schema = z.object({
  login: z.string().trim().min(1, 'Enter your phone number or email'),
  password: z.string().min(1, 'Enter your password'),
})
type Credentials = z.infer<typeof schema>

/** Only paths inside this app, so a crafted link cannot send someone elsewhere. */
export const safeNext = (next: string | null) =>
  next && next.startsWith('/') && !next.startsWith('//') && !next.startsWith('/\\') ? next : null

export function Component() {
  useTheme('field')
  const [params] = useSearchParams()
  const { status, user, start } = useAuth()
  const form = useForm<Credentials>({
    resolver: zodResolver(schema),
    defaultValues: { login: '', password: '' },
  })
  const config = useQuery({
    queryKey: ['public-config'],
    queryFn: () => unwrap(api.GET('/api/v1/public/config')),
    staleTime: Infinity,
  })
  const login = useMutation({
    mutationFn: (body: Credentials) => unwrap(api.POST('/api/v1/auth/login', { body })),
    onSuccess: start,
  })

  if (status === 'signedIn' && user) {
    return <Navigate to={safeNext(params.get('next')) ?? HOME_FOR[user.role]} replace />
  }

  const submit = form.handleSubmit((body) => login.mutate(body))
  const { errors } = form.formState

  return (
    <main className="mx-auto max-w-sm px-4 py-10">
      <Link to="/" className="text-sm text-accent">
        ← ReliefGrid
      </Link>
      <h1 className="mt-4 mb-6 text-2xl font-semibold">Sign in</h1>
      <form onSubmit={submit} className="space-y-4" noValidate>
        <Field label="Phone number or email" error={errors.login?.message}>
          {(a11y) => <Input {...a11y} autoComplete="username" {...form.register('login')} />}
        </Field>
        <Field label="Password" error={errors.password?.message}>
          {(a11y) => (
            <Input
              {...a11y}
              type="password"
              autoComplete="current-password"
              {...form.register('password')}
            />
          )}
        </Field>
        {login.error && (
          <p role="alert" className="text-sm text-danger-ink">
            {login.error instanceof ApiError ? login.error.message : 'Sign-in failed.'}
          </p>
        )}
        <Button type="submit" size="lg" className="w-full" disabled={login.isPending}>
          {login.isPending ? 'Signing in…' : 'Sign in'}
        </Button>
      </form>

      {config.data?.demo_mode && (
        <section className="mt-8 border-t border-line pt-4">
          <h2 className="mb-2 text-sm font-medium text-dim">Demo accounts</h2>
          <div className="grid grid-cols-2 gap-2">
            {config.data.demo_accounts.map((account) => (
              <Button
                key={account.login}
                variant="outline"
                size="sm"
                onClick={() => {
                  form.setValue('login', account.login)
                  form.setValue('password', config.data.demo_password ?? '')
                  void submit()
                }}
              >
                {account.label}
              </Button>
            ))}
          </div>
        </section>
      )}
    </main>
  )
}
