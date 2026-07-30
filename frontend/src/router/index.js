import { createRouter, createWebHistory } from "vue-router";

const routes = [
  {
    path: "/",
    redirect: "/home",
  },
  {
    path: "/home",
    name: "导航首页",
    component: () => import("../views/NavigationLanding.vue"),
  },
  {
    path: "/login",
    name: "登录",
    component: () => import("../views/LoginPage.vue"),
  },
  {
    path: "/register",
    name: "注册",
    component: () => import("../views/RegisterPage.vue"),
  },
  {
    path: "/forgot-password",
    name: "忘记密码",
    component: () => import("../views/ForgotPasswordPage.vue"),
  },
  {
    path: "/detection",
    name: "智能检测",
    component: () => import("../views/DetectionPage.vue"),
  },
  {
    path: "/governance",
    name: "国土治理",
    component: () => import("../views/GovernancePage.vue"),
  },
  {
    path: "/change-audit",
    name: "变化审计",
    component: () => import("../views/ChangeAuditPage.vue"),
  },
  {
    path: "/history",
    name: "历史记录",
    component: () => import("../views/HistoryPage.vue"),
  },
  {
    path: "/qa",
    name: "AI问答",
    component: () => import("../views/QAPage.vue"),
  },
  {
    path: "/targets",
    name: "目标库",
    component: () => import("../views/TargetsPage.vue"),
  },
  {
    path: "/profile",
    name: "个人中心",
    component: () => import("../views/ProfilePage.vue"),
  },
  {
    path: "/classification-report",
    name: "分类报告",
    component: () => import("../views/ClassificationReportPage.vue"),
  },
];

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
});

router.beforeEach((to, from, next) => {
  const token = localStorage.getItem("token");
  const authPaths = ["/login", "/register", "/forgot-password"];

  if (authPaths.includes(to.path)) {
    if (token) {
      next("/home");
    } else {
      next();
    }
  } else if (!token) {
    next("/login");
  } else {
    next();
  }
});

export default router;
