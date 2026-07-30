import request from '../utils/request'

export const listGovernanceProjects = () => request({ url: '/governance/projects', method: 'get' })

export const getGovernanceDashboard = (projectId) => request({
  url: '/governance/dashboard', method: 'get', params: projectId ? { project_id: projectId } : {},
})
export const getProjectGovernanceInsights = (projectId) => request({ url: `/governance/projects/${projectId}/insights`, method: 'get' })
export const getProjectGovernanceCalendar = (projectId, daysAhead = 90) => request({ url: `/governance/projects/${projectId}/calendar`, method: 'get', params: { days_ahead: daysAhead } })
export const downloadProjectGovernanceCalendar = (projectId) => request({ url: `/governance/projects/${projectId}/calendar.ics`, method: 'get', responseType: 'blob' })
export const runGovernanceCapacityScenario = (projectId, data) => request({ url: `/governance/projects/${projectId}/capacity-scenario`, method: 'post', data })
export const listStakeholderReports = (projectId, params = {}) => request({ url: `/governance/projects/${projectId}/stakeholder-reports`, method: 'get', params })
export const createStakeholderReport = (projectId, data) => request({ url: `/governance/projects/${projectId}/stakeholder-reports`, method: 'post', data })
export const triageStakeholderReport = (reportId, data) => request({ url: `/governance/stakeholder-reports/${reportId}/triage`, method: 'post', data })
export const convertStakeholderReportToCase = (reportId) => request({ url: `/governance/stakeholder-reports/${reportId}/convert-to-case`, method: 'post' })
export const getProjectRetentionPolicy = (projectId) => request({ url: `/governance/projects/${projectId}/retention-policy`, method: 'get' })
export const updateProjectRetentionPolicy = (projectId, data) => request({ url: `/governance/projects/${projectId}/retention-policy`, method: 'put', data })
export const listRemediationPrograms = (projectId) => request({ url: `/governance/projects/${projectId}/remediation-programs`, method: 'get' })
export const createRemediationProgram = (projectId, data) => request({ url: `/governance/projects/${projectId}/remediation-programs`, method: 'post', data })
export const updateRemediationProgram = (programId, data) => request({ url: `/governance/remediation-programs/${programId}`, method: 'put', data })
export const linkRemediationProgramCases = (programId, caseIds) => request({ url: `/governance/remediation-programs/${programId}/cases`, method: 'post', data: { case_ids: caseIds } })
export const unlinkRemediationProgramCase = (programId, caseId) => request({ url: `/governance/remediation-programs/${programId}/cases/${caseId}`, method: 'delete' })
export const createProgramMilestone = (programId, data) => request({ url: `/governance/remediation-programs/${programId}/milestones`, method: 'post', data })
export const updateProgramMilestone = (milestoneId, data) => request({ url: `/governance/program-milestones/${milestoneId}`, method: 'put', data })
export const appendProgramFinanceEntry = (programId, data) => request({ url: `/governance/remediation-programs/${programId}/finance-entries`, method: 'post', data })

export const listLandAssets = (projectId) => request({ url: `/governance/projects/${projectId}/assets`, method: 'get' })
export const createLandAsset = (projectId, data) => request({ url: `/governance/projects/${projectId}/assets`, method: 'post', data })
export const updateLandAsset = (assetId, data) => request({ url: `/governance/assets/${assetId}`, method: 'put', data })
export const deleteLandAsset = (assetId) => request({ url: `/governance/assets/${assetId}`, method: 'delete' })
export const importLandAssetsGeoJson = (projectId, formData) => request({ url: `/governance/projects/${projectId}/assets/import-geojson`, method: 'post', data: formData, timeout: 120000 })
export const exportLandAssetsGeoJson = (projectId) => request({ url: `/governance/projects/${projectId}/assets/export.geojson`, method: 'get', responseType: 'blob' })

export const listPolicyRules = (projectId) => request({ url: `/governance/projects/${projectId}/rules`, method: 'get' })
export const createPolicyRule = (projectId, data) => request({ url: `/governance/projects/${projectId}/rules`, method: 'post', data })
export const updatePolicyRule = (ruleId, data) => request({ url: `/governance/rules/${ruleId}`, method: 'put', data })
export const testPolicyRule = (ruleId, signal) => request({ url: `/governance/rules/${ruleId}/test`, method: 'post', data: { signal } })
export const bootstrapPolicyRules = (projectId) => request({ url: `/governance/projects/${projectId}/rules/bootstrap`, method: 'post' })

export const listGovernanceCases = (params = {}) => request({ url: '/governance/cases', method: 'get', params })
export const bulkGovernanceCaseActions = (data) => request({ url: '/governance/cases/bulk-actions', method: 'post', data })
export const getFieldRoutePlan = (params) => request({ url: '/governance/field-operations/route-plan', method: 'get', params })
export const createGovernanceCase = (projectId, data) => request({ url: `/governance/projects/${projectId}/cases`, method: 'post', data })
export const getGovernanceCase = (caseId) => request({ url: `/governance/cases/${caseId}`, method: 'get' })
export const exportGovernanceCasesCsv = (projectId) => request({ url: '/governance/cases-export.csv', method: 'get', params: projectId ? { project_id: projectId } : {}, responseType: 'blob' })
export const downloadCaseDossier = (caseId) => request({ url: `/governance/cases/${caseId}/dossier.zip`, method: 'get', responseType: 'blob', timeout: 120000 })
export const transitionGovernanceCase = (caseId, data) => request({ url: `/governance/cases/${caseId}/transition`, method: 'post', data })
export const createFieldWorkOrder = (caseId, data) => request({ url: `/governance/cases/${caseId}/work-orders`, method: 'post', data })
export const updateFieldWorkOrder = (orderId, data) => request({ url: `/governance/work-orders/${orderId}`, method: 'put', data })
export const addCaseEvidence = (caseId, formData) => request({
  url: `/governance/cases/${caseId}/evidence`, method: 'post', data: formData, timeout: 120000,
})
export const verifyCaseLedger = (caseId) => request({ url: `/governance/cases/${caseId}/ledger/verify`, method: 'get' })
export const ingestAnalysisSignals = (analysisId) => request({ url: `/governance/analyses/${analysisId}/ingest`, method: 'post' })

export const listMonitoringPlans = (projectId) => request({ url: `/governance/projects/${projectId}/monitoring-plans`, method: 'get' })
export const createMonitoringPlan = (projectId, data) => request({ url: `/governance/projects/${projectId}/monitoring-plans`, method: 'post', data })
export const updateMonitoringPlan = (planId, data) => request({ url: `/governance/monitoring-plans/${planId}`, method: 'put', data })
export const completeMonitoringCycle = (planId) => request({ url: `/governance/monitoring-plans/${planId}/complete-cycle`, method: 'post' })

export const getComplianceOverview = (projectId) => request({ url: `/governance/projects/${projectId}/compliance`, method: 'get' })
export const createComplianceIndicator = (projectId, data) => request({ url: `/governance/projects/${projectId}/indicators`, method: 'post', data })
export const updateComplianceIndicator = (indicatorId, data) => request({ url: `/governance/indicators/${indicatorId}`, method: 'put', data })
export const recordIndicatorObservation = (indicatorId, data) => request({ url: `/governance/indicators/${indicatorId}/observations`, method: 'post', data })
export const createRegulatoryDocument = (assetId, formData) => request({ url: `/governance/assets/${assetId}/documents`, method: 'post', data: formData, timeout: 120000 })

export const listProjectMembers = (projectId) => request({ url: `/governance/projects/${projectId}/members`, method: 'get' })
export const addProjectMember = (projectId, data) => request({ url: `/governance/projects/${projectId}/members`, method: 'post', data })
export const updateProjectMember = (memberId, role) => request({ url: `/governance/members/${memberId}`, method: 'put', data: { role } })
export const removeProjectMember = (memberId) => request({ url: `/governance/members/${memberId}`, method: 'delete' })
export const listProjectAuditLog = (projectId) => request({ url: `/governance/projects/${projectId}/audit-log`, method: 'get' })
export const getGovernanceOperationsHealth = (projectId, maxStorageChecks = 500) => request({ url: '/governance/operations/health', method: 'get', params: projectId ? { project_id: projectId, max_storage_checks: maxStorageChecks } : { max_storage_checks: maxStorageChecks }, timeout: 300000 })
export const downloadProjectBackup = (projectId) => request({ url: `/governance/projects/${projectId}/backup.zip`, method: 'get', responseType: 'blob', timeout: 600000 })
export const validateProjectBackup = (formData) => request({ url: '/governance/backups/validate', method: 'post', data: formData, timeout: 600000 })

export const listGovernanceNotifications = (unreadOnly = false) => request({
  url: '/governance/notifications', method: 'get', params: { unread_only: unreadOnly },
})
export const readGovernanceNotification = (notificationId) => request({ url: `/governance/notifications/${notificationId}/read`, method: 'put' })
export const readAllGovernanceNotifications = () => request({ url: '/governance/notifications/read-all', method: 'put' })
