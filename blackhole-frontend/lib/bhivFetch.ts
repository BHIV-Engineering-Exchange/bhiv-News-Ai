type SignInPopupHandler = () => Promise<boolean>

let signInPopupHandler: SignInPopupHandler | null = null

export function registerSignInPopupHandler(handler: SignInPopupHandler | null): void {
  signInPopupHandler = handler
}

async function isSignInRequiredResponse(response: Response): Promise<boolean> {
  if (response.status !== 401 && response.status !== 403) {
    return false
  }
  if (response.status === 401) {
    return true
  }
  try {
    const data = await response.clone().json()
    return (
      data?.code === 'signin_required' ||
      data?.detail?.code === 'signin_required' ||
      data?.error === 'Sign in to continue'
    )
  } catch {
    return false
  }
}

export async function bhivFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const withCredentials: RequestInit = {
    ...init,
    credentials: 'include',
  }

  const response = await fetch(input, withCredentials)

  if (signInPopupHandler && (await isSignInRequiredResponse(response))) {
    const signedIn = await signInPopupHandler()
    if (signedIn) {
      return fetch(input, withCredentials)
    }
  }

  return response
}
