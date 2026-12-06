/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  /** 列表筛选字段；缺省取前三个字段。 */
  filters?: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
}

/** 监管续查联上的分段记录，供企业监管和管控措施两个页面共用。 */
export type SegmentRecord = {
  归属单位?: string
  可核实单位?: string[]
  核实状态?: string
  核实单位?: string
  核实结论?: string
  核实时间?: string
  办理资格单位?: string
  办理资格时间?: string
  办理资格状态?: string
  采用单位?: string
  采用时间?: string
  结算状态?: string
  结算时间?: string
  结算单位?: string
  整改检查编号?: string
  发起整改单位?: string
  发起整改时间?: string
  [field: string]: unknown
}

export type SupervisionSlip = EntryRow & {
  联编号: string
  原检查编号: string
  关联地块: string
  区县?: string
  排口: string
  原责任单位: string
  新责任单位: string
  管控区域?: string
  移交状态: string
  旧登记?: string
  东段状态?: string
  西段状态?: string
  可发起整改单位?: string
  当前办理资格?: Record<string, string>
  分段结算?: Record<string, string>
  可办理分段?: string[]
  分段记录?: Record<string, SegmentRecord>
}

/** 按原检查编号回看的续办视图。 */
export type ContinuationView = {
  检查编号: string
  检查: EntryRow
  监管续查联: SupervisionSlip | null
  原企业名称: string
  当时管控责任人: string
  当前可办理分段: string[]
  有效责任人: string
  办理资格: Record<string, string>
  分段结算: Record<string, string>
  移交状态: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
