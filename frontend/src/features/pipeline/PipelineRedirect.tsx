import { Navigate, useParams } from 'react-router-dom';

/** A esteira é a tela padrão do projeto: /p/:slug leva para /p/:slug/pipeline. */
export default function PipelineRedirect() {
  const { slug = '' } = useParams();
  return <Navigate to={`/p/${slug}/pipeline`} replace />;
}
