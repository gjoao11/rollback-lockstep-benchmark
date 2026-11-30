# Bancada de benchmark: Rollback Netcode × Delay-Based Lockstep

Código e dados do artigo *Avaliação experimental de responsividade e custo computacional de Rollback
Netcode e Delay-Based Lockstep em uma simulação determinística em tempo real*, de Anthony Felipe
Oliveira Vaz, Enzo Lucca Oliveira Lima e João Gilberto Pereira dos Santos (Universidade Católica do
Salvador).

A bancada compara os dois modelos de sincronização sobre a mesma simulação determinística: a lógica
de um jogo de luta 2D simplificado para dois participantes, só com aritmética inteira, sem
renderização nem som, com entradas geradas automaticamente. Cada execução usa três processos na mesma
máquina, comunicando-se por UDP em *loopback*: duas instâncias da simulação e um emulador de rede.

## Estrutura

| Caminho | Conteúdo |
|---|---|
| `bench/sim.py` | simulação determinística, *checksum* do estado e carga artificial |
| `bench/bot.py` | gerador de entradas por semente |
| `bench/protocol.py` | pacotes UDP com entradas redundantes e confirmação |
| `bench/netem.py` | emulador de rede: atraso, jitter e perda |
| `bench/session.py` | Delay-Based Lockstep e Rollback Netcode |
| `bench/peer.py` | processo de cada instância: relógio de 60 Hz, medições e registros |
| `bench/quality.py` | detecção de interferência do sistema operacional |
| `run_matrix.py` | executa os experimentos |
| `analysis/` | estatísticas, figuras e tabelas |
| `dados/` | resultados por execução e estatísticas usados no artigo |
| `tests/` | testes automatizados |

## Experimentos

| Experimento | Fatores | Execuções | Duração |
|---|---|---|---|
| `exp1` (rede) | atraso {0, 25, 50, 100 ms} × jitter {0, 10, 25 ms} × perda {0, 2, 5 %}, carga 0; 5 repetições | 360 | ~3,5 h |
| `exp2` (carga) | carga por quadro {0, 1, 2, 3, 4, 6, 8 ms}, rede 50 ms / 10 ms / 2 %; 10 repetições | 140 | ~1,5 h |

Atraso e jitter são por sentido. Cada execução tem 1.920 quadros: 120 de aquecimento, descartados, e
1.800 medidos. Em cada repetição, os dois modelos usam as mesmas sementes de entrada e de rede.

## Instalação

Os experimentos do artigo rodaram em Windows 11 com Python 3.14.5 e as versões fixadas em
`requirements.txt`. No PowerShell:

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest tests -q
```

O último comando deve terminar com `52 passed`.

## Reproduzir a análise do artigo

Baixe `results-raw.zip` na página de *Releases* (51 MB), com os registros por quadro das 500
execuções, e extraia na raiz do repositório, o que cria a pasta `results/`. Depois:

```powershell
.venv\Scripts\python -m analysis.analyze results   # estatísticas, figuras e tabelas
.venv\Scripts\python -m analysis.checks results    # perda observada, modelo (1 + k)c e profundidades
```

Os arquivos `runs.csv`, `stats_*.csv` e `paired_*.csv` gerados devem ser iguais aos de `dados/`.

## Repetir os experimentos

Use um nome curto para a máquina e uma pasta própria para os seus resultados:

```powershell
.venv\Scripts\python run_matrix.py pilot --root results_minha --machine minha   # ~2 min
.venv\Scripts\python run_matrix.py exp1 --root results_minha --machine minha
.venv\Scripts\python run_matrix.py exp2 --root results_minha --machine minha
.venv\Scripts\python -m analysis.analyze results_minha
```

Sem `--machine`, o nome do computador é gravado no `env.json`.

Antes do lote, ligue o computador na tomada, escolha o modo de energia de máximo desempenho, desative
a suspensão e feche os outros programas. Um lote interrompido continua de onde parou quando o mesmo
comando é executado de novo. No registro de progresso, `RETRIED` indica uma execução repetida por
interferência do sistema operacional, e `INCOMPLETE`, uma que não terminou.

Máquinas diferentes são analisadas separadamente; para compará-las:

```powershell
.venv\Scripts\python -m analysis.compare_machines results results_minha --out results\compare
```

## Dados

`dados/runs.csv` tem uma linha por execução. Principais colunas:

| Coluna | Significado |
|---|---|
| `exp`, `mode`, `rep` | experimento, modelo e repetição |
| `delay`, `jitter`, `loss`, `load_ms` | condição de rede e carga |
| `resp_p50_ms`, `resp_p95_ms`, `resp_p99_ms` | atraso de resposta ao comando local |
| `work_p50_ms`, `work_p95_ms`, `work_p99_ms` | tempo de processamento por quadro, sem as esperas |
| `over_budget_pct` | quadros acima de 16,67 ms (%) |
| `stall_frames_pct`, `fps`, `cpu_pct` | quadros com espera (%), quadros por segundo e uso de CPU (%) |
| `rollbacks_per_s`, `mean_depth`, `max_depth` | frequência e profundidade dos rollbacks |
| `desyncs`, `hiccups` | divergências de *checksum* e quadros com interferência |

`stats_*.csv` traz a comparação por condição (δ de Cliff, intervalo por *bootstrap*, Mann-Whitney e
Holm) e `paired_*.csv`, o teste de Wilcoxon pareado.

## Licença

MIT. Veja [LICENSE](LICENSE).
