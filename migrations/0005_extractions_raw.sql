-- 0005: guardar a resposta bruta da LLM (Fase 3, D39).
-- Com ela, uma correção no verificador de citações volta a correr sobre as
-- respostas já pagas (radar-py reverify), sem chamar o modelo outra vez.
ALTER TABLE extractions ADD COLUMN raw TEXT;
