import { LoginForm } from "./login-form";

export default function LoginPage() {
  return (
    <main className="flex min-h-screen items-center justify-center p-6">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
        <div className="mb-6 text-center">
          <div className="text-2xl font-semibold text-blue-800">JobDesk</div>
          <p className="mt-1 text-sm text-slate-500">Daily jobs, tailored resumes, one place.</p>
        </div>
        <LoginForm />
      </div>
    </main>
  );
}
