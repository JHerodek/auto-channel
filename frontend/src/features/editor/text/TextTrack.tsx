// Trilha de texto (F3-T17, passo 1): um bloco por texto, arrastável e aparável. Cada bloco
// gruda nas bordas dos clipes e dos outros textos (nunca no próprio cursor nem em si mesmo).
import { snapTargets } from '../snap';
import type { TimelineDoc } from '../types';
import { TextBlock } from './TextBlock';

interface TextTrackProps {
  doc: TimelineDoc;
  zoom: number;
  selectedTextId: string | null;
  onSelect: (id: string) => void;
  onMove: (id: string, toFrame: number) => void;
  onTrim: (id: string, edge: 'start' | 'end', deltaFrames: number) => void;
  onDelete: (id: string) => void;
  onGuide: (frame: number | null) => void;
}

export function TextTrack(props: TextTrackProps) {
  const { doc, zoom, selectedTextId, onSelect, onMove, onTrim, onDelete, onGuide } = props;
  return (
    <>
      {doc.texts.map((text) => (
        <TextBlock
          key={text.id}
          text={text}
          fps={doc.fps}
          zoom={zoom}
          selected={text.id === selectedTextId}
          snapTargets={snapTargets(
            doc.clips,
            doc.texts.filter((other) => other.id !== text.id),
            [],
          )}
          onSelect={() => {
            onSelect(text.id);
          }}
          onMove={(toFrame) => {
            onMove(text.id, toFrame);
          }}
          onTrim={(edge, delta) => {
            onTrim(text.id, edge, delta);
          }}
          onDelete={() => {
            onDelete(text.id);
          }}
          onGuide={onGuide}
        />
      ))}
    </>
  );
}
