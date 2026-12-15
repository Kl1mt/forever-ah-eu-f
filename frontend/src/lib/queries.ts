import { useQuery } from '@tanstack/react-query'
import { api, type Health, type SettingsResponse, type SystemInfo } from '@/lib/api'

export const useHealth = () =>
  useQuery({ queryKey: ['health'], queryFn: () => api<Health>('/health'), refetchInterval: 60_000 })

export const useSystem = () =>
  useQuery({ queryKey: ['system'], queryFn: () => api<SystemInfo>('/system'), refetchInterval: 120_000 })

export const useSettings = () => useQuery({ queryKey: ['settings'], queryFn: () => api<SettingsResponse>('/settings') })
