<template>
  <router-view v-if="isAuthPage" />
  <MainLayout v-else>
    <template #content>
      <router-view />
    </template>
  </MainLayout>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import MainLayout from './layouts/MainLayout.vue'

const route = useRoute()

const isAuthPage = computed(() => {
  const authPaths = ['/login', '/register', '/forgot-password']
  return authPaths.includes(route.path)
})
</script>
