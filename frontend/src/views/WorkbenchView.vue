<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button v-if="canCreate" class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <form v-if="supportsContinuation" class="filter-bar continuation-bar" @submit.prevent="lookupContinuation()">
      <label class="filter-item">
        <span>按原检查编号回看</span>
        <input v-model="checkNumber" data-testid="continuation-check-number" placeholder="如 SUP-2026-0001" />
      </label>
      <label class="filter-item">
        <span>有效责任人</span>
        <input v-model="responsibleUnit" data-testid="continuation-unit" placeholder="按责任单位锁定可办理分段" />
      </label>
      <button class="btn" data-testid="continuation-query" type="submit">回看续查联</button>
      <p v-if="continuationMessage" class="continuation-hint" data-testid="continuation-message">
        {{ continuationMessage }}
      </p>
    </form>

    <article v-if="continuation" class="continuation-card" data-testid="continuation-card">
      <header>
        <strong>{{ continuation.检查编号 }}</strong>
        <span class="continuation-origin">
          原企业：{{ continuation.原企业名称 }} · 当时管控责任人：{{ continuation.当时管控责任人 || '未登记' }}
        </span>
        <button class="btn ghost" type="button" @click="closeContinuation">关闭</button>
      </header>
      <p>
        移交状态：{{ continuation.移交状态 }}
        <template v-if="continuation.监管续查联">
          · 续查联 {{ continuation.监管续查联.联编号 }}
          · 当前可发起整改：{{ continuation.监管续查联.可发起整改单位 || '尚未明确' }}
        </template>
      </p>
      <div v-if="continuation.监管续查联" class="segment-grid">
        <div v-for="segment in segments" :key="segment" class="segment-card">
          <h4>{{ segment }}</h4>
          <p>{{ segmentState(segment) }}</p>
          <p class="segment-meta">
            资格：{{ continuation.办理资格[segment] || '未领取' }} ·
            结算：{{ continuation.分段结算[segment] || '未结算' }}
          </p>
          <p v-if="continuation.监管续查联.分段记录?.[segment]?.整改检查编号" class="segment-meta">
            整改检查：{{ continuation.监管续查联.分段记录[segment].整改检查编号 }}
          </p>
        </div>
      </div>
      <p v-if="continuation.监管续查联?.旧登记" class="continuation-origin">
        旧登记：{{ continuation.监管续查联.旧登记 }}
      </p>
      <p class="continuation-hint">可按原检查号回看旧登记和当前谁可发起整改；分段状态随续查联实时刷新。</p>
    </article>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ displayCell(row, column) }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="row['续查联编号']"
              class="link"
              type="button"
              :data-testid="`link-${row.id}`"
              @click="openSlip(row['续查联编号'])"
            >
              续查联详情
            </button>
            <button
              v-if="supportsContinuation && row['检查编号']"
              class="link"
              type="button"
              :data-testid="`view-${row.id}`"
              @click="viewRowContinuation(row)"
            >
              按原检查号回看
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 3" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <footer class="page-foot">
      <div class="pager">
        <button class="btn ghost" data-testid="prev-page" type="button" :disabled="page <= 1" @click="changePage(-1)">
          上一页
        </button>
        <span data-testid="page-indicator">第 {{ page }} 页 / 共 {{ pageCount }} 页</span>
        <button class="btn ghost" data-testid="next-page" type="button" :disabled="page >= pageCount" @click="changePage(1)">
          下一页
        </button>
      </div>
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text" data-testid="error">{{ errorMessage }}</span>
      <span v-if="actionMessage" class="action-text" data-testid="action-message">{{ actionMessage }}</span>
    </footer>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in createFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  loadContinuation,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { ContinuationView, EntryRow, SupervisionSlip } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const errorMessage = ref('')
const actionMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.filters ?? meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const supportsContinuation = meta.key === 'enterprise_super' || meta.key === 'control_measure'
const canCreate = meta.key !== 'rectification_check'
const checkNumber = ref('')
const responsibleUnit = ref('')
const continuation = ref<ContinuationView | null>(null)
const continuationMessage = ref('')
const segments = ['东段', '西段']
const pageCount = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
const createFields = computed(() => {
  if (meta.key === 'supervision_slip') {
    return ['原检查编号', '关联地块', '区县', '排口', '新责任单位', '备注说明']
  }
  return meta.fields
})
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function displayCell(row: EntryRow, column: string): string {
  const value = row[column]
  if (value === undefined || value === null || value === '') return '—'
  if (typeof value === 'object') {
    if ('核实状态' in (value as Record<string, unknown>)) {
      const seg = value as Record<string, unknown>
      return String(seg.核实状态 ?? '待复查')
    }
    return Object.entries(value as Record<string, unknown>)
      .map(([key, item]) => `${key}:${item}`)
      .join('，')
  }
  return String(value)
}

function segmentState(segment: string): string {
  const slip = continuation.value?.监管续查联 as SupervisionSlip | null | undefined
  if (!slip) return '未关联续查联'
  return (segment === '东段' ? slip.东段状态 : slip.西段状态) || '待复查'
}

function resetFilters() {
  filters.value = {}
  page.value = 1
  void reload()
}

function changePage(delta: number) {
  const next = Math.min(pageCount.value, Math.max(1, page.value + delta))
  if (next === page.value) return
  page.value = next
  void reload()
}

async function lookupContinuation(check = checkNumber.value) {
  continuationMessage.value = ''
  errorMessage.value = ''
  const wanted = check.trim()
  if (!wanted) {
    continuationMessage.value = '请输入原检查编号'
    return
  }
  try {
    continuation.value = await loadContinuation(wanted, responsibleUnit.value.trim())
  } catch (error) {
    continuation.value = null
    continuationMessage.value = error instanceof Error ? error.message : '续查联读取失败'
  }
}

function viewRowContinuation(row: EntryRow) {
  checkNumber.value = String(row['检查编号'] ?? '')
  responsibleUnit.value = String(row['责任单位'] ?? '')
  void lookupContinuation(checkNumber.value)
}

function closeContinuation() {
  continuation.value = null
  continuationMessage.value = ''
}

/** 从管控档案或监管档案跳到续查联：用联编号作为回看入口。 */
function openSlip(linkNumber: unknown) {
  const wanted = String(linkNumber ?? '').trim()
  if (!wanted) return
  checkNumber.value = wanted
  void lookupContinuationByLink(wanted)
}

/** 按联编号领回时后端按“检查编号”查不到，改用续查联列表定位。 */
async function lookupContinuationByLink(linkNumber: string) {
  continuationMessage.value = ''
  errorMessage.value = ''
  try {
    const payload = await listEntries('supervision_slip', { 联编号: linkNumber }, 1, 50)
    const slip = payload.items.find((item) => String(item['联编号']) === linkNumber)
    if (!slip) {
      continuationMessage.value = `续查联 ${linkNumber} 不存在或已归档`
      continuation.value = null
      return
    }
    continuation.value = {
      检查编号: String(slip['原检查编号'] ?? ''),
      检查: slip as EntryRow,
      监管续查联: slip as unknown as SupervisionSlip,
      原企业名称: String(slip['原责任单位'] ?? ''),
      当时管控责任人: '',
      当前可办理分段: ((slip['可办理分段'] as unknown as string[] | undefined) ?? []),
      有效责任人: String(slip['可发起整改单位'] ?? ''),
      办理资格: ((slip['当前办理资格'] as unknown as Record<string, string> | undefined) ?? {}),
      分段结算: ((slip['分段结算'] as unknown as Record<string, string> | undefined) ?? {}),
      移交状态: String(slip['移交状态'] ?? ''),
    }
  } catch (error) {
    continuation.value = null
    continuationMessage.value = error instanceof Error ? error.message : '续查联读取失败'
  }
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(createFields.value.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  actionMessage.value = ''
  try {
    const context: { unit?: string; segments?: string[] } = {}
    if (supportsContinuation) {
      const unit = responsibleUnit.value.trim() || String(row['责任单位'] ?? '')
      if (unit) context.unit = unit
    }
    if (action === '领取东段' || action === '领取西段' || action === '领取东西两段') {
      context.segments = action === '领取东段' ? ['东段'] : action === '领取西段' ? ['西段'] : ['东段', '西段']
    }
    const result = await applyAction(meta.key, Number(row.id), action, context)
    if (!result.ok) throw new Error(result.message)
    actionMessage.value = result.message
    await reload()
    if (continuation.value) await lookupContinuation(continuation.value.检查编号)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value, page.value, pageSize)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
    if (page.value > pageCount.value) page.value = pageCount.value
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
