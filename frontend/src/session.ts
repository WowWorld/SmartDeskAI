import { reactive } from 'vue'
import { api } from './api'
import type { Meta, User } from './types'

export const session = reactive<{ meta: Meta | null; customer: User | null; staff: User | null }>({ meta: null, customer: null, staff: null })

export async function loadSession() {
  const [meta, who] = await Promise.all([api.get<Meta>('/meta'), api.get<{ customer: User | null; staff: User | null }>('/session')])
  Object.assign(session, { meta, ...who })
}

export function signedIn(user: User) {
  if (user.role === 'customer') session.customer = user
  else session.staff = user
}

export const homeOf = (user: User) => ({ customer: '/chat', agent: '/desk', admin: '/admin' })[user.role]

export async function signOut(side: 'customer' | 'staff') {
  await api.post(`/logout/${side}`)
  session[side] = null
}
