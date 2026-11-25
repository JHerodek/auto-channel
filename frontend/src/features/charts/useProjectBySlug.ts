// Resolve o projeto pela slug da rota, com os estados de carga, erro e "não encontrado".
import { api } from '@/api/client';

export function useProjectBySlug(slug: string) {
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const project = projects.data?.items.find((item) => item.slug === slug);
  return {
    projects,
    project,
    projectId: project?.id ?? '',
    notFound: projects.isSuccess && project === undefined,
  };
}
