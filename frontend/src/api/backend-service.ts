import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, ContinuationView, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
  page = 1,
  size = 200,
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', String(size))
  query.set('page', String(page))
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  const result: PageResult = await response.json()
  return result
}

/** 工作台一次性取全量（兼容原有调用），翻页场景直接调用 listEntries。 */
export async function listAllEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const items: EntryRow[] = []
  let total = 0
  for (let page = 1; ; page++) {
    const result = await listEntries(key, filters, page)
    items.push(...result.items)
    total = result.total
    if (!result.items.length || items.length >= total) {
      return { ...result, items, total }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  context: { unit?: string; segments?: string[]; conclusion?: string; remark?: string } = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, ...context }),
  })
  return await response.json()
}

/** 按原检查编号回看续查联：翻页、回到筛选、收到移交后仍是稳定入口。 */
export async function loadContinuation(
  checkNumber: string,
  unit = '',
): Promise<ContinuationView> {
  const query = new URLSearchParams({ check_number: checkNumber })
  if (unit) query.set('unit', unit)
  const response = await request(`/api/cross-link/continuation?${query}`)
  if (!response.ok) throw new Error(`检查编号 ${checkNumber} 不存在或已归档`)
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
