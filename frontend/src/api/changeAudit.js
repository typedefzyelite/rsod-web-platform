import request from "../utils/request";

export const listAuditProjects = () => request({ url: "/change-audit/projects", method: "get" });

export const createAuditProject = (formData) => request({
  url: "/change-audit/projects",
  method: "post",
  data: formData,
});

export const getAuditProject = (id) => request({ url: `/change-audit/projects/${id}`, method: "get" });

export const updateAuditProject = (id, data) => request({ url: `/change-audit/projects/${id}`, method: "put", data });

export const deleteAuditProject = (id) => request({ url: `/change-audit/projects/${id}`, method: "delete" });

export const runChangeAnalysis = (projectId, formData) => request({
  url: `/change-audit/projects/${projectId}/analyses`,
  method: "post",
  data: formData,
  timeout: 30 * 60 * 1000,
});

export const submitChangeAnalysis = (projectId, formData) => request({
  url: `/change-audit/projects/${projectId}/analysis-jobs`,
  method: "post",
  data: formData,
  timeout: 10 * 60 * 1000,
});

export const getAnalysisJob = (jobId) => request({
  url: `/change-audit/analysis-jobs/${jobId}`,
  method: "get",
});

export const retryAnalysisJob = (jobId) => request({
  url: `/change-audit/analysis-jobs/${jobId}/retry`,
  method: "post",
});

export const cancelAnalysisJob = (jobId) => request({
  url: `/change-audit/analysis-jobs/${jobId}/cancel`,
  method: "post",
});

export const downloadEvidence = (analysisId) => request({
  url: `/change-audit/analyses/${analysisId}/evidence.zip`,
  method: "get",
  responseType: "blob",
  timeout: 120000,
});

export const downloadAuditPdf = (analysisId) => request({
  url: `/change-audit/analyses/${analysisId}/report.pdf`,
  method: "get",
  responseType: "blob",
  timeout: 120000,
});

export const reviewAnalysis = (analysisId, data) => request({
  url: `/change-audit/analyses/${analysisId}/review`,
  method: "put",
  data,
});

export const correctAnalysisPatch = (analysisId, patchId, data) => request({
  url: `/change-audit/analyses/${analysisId}/patches/${patchId}/corrections`,
  method: "post",
  data,
});
