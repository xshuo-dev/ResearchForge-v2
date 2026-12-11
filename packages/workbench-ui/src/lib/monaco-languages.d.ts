// Side-effect module: importing it registers every basic language with Monaco.
// It exports nothing, so the dynamic import is declared here instead of letting
// TypeScript infer an implicit `any` (TS7016).
declare module "monaco-editor/esm/vs/basic-languages/monaco.contribution";
