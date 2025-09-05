# SysAdminBot - Sistema Integral de Moderação para Telegram

Um bot completo e profissional de moderação para Telegram com funcionalidades avançadas de administração, estatísticas, regras dinâmicas e moderação automática.

## 🚀 Características Principais

### ✅ Verificação de Saúde Rigorosa
- **Função de debug obrigatória** que testa a conexão com a API do Telegram antes da inicialização
- Verificação HTTP da API getMe com validação completa
- Logs detalhados de inicialização e status

### 🔧 Sistema de Configuração Robusto
- **Prioridade 1**: Variável de ambiente `BOT_TOKEN`
- **Prioridade 2**: Arquivo `config.json`
- **Prioridade 3**: Input manual (desenvolvimento)
- Configuração de administradores via `ADMIN_IDS`

### 👮 Comandos de Administração Avançados
- `/warn [@username | reply] [motivo]` - Sistema de advertências
- `/ban [@username | reply] [motivo] [--del-days N]` - Ban com opção de deletar histórico
- `/mute [@username | reply] [tempo] [motivo]` - Mute temporal (1h, 30m, 1d)
- `/info [@username | reply]` - Painel completo de informações do usuário
- `/broadcast [mensagem]` - Envio em massa com confirmação

### 📊 Sistema de Estatísticas e Ranking
- `/stats` - Estatísticas completas do grupo
- `/rep_top [N]` - Ranking de reputação
- `/msg_top [N]` - Ranking de atividade (mensagens)
- `/vip` - Top 5 membros VIP (reputação + atividade)

### 📋 Regras Dinâmicas e Welcome
- `/set_welcome [mensagem]` - Mensagem personalizada de boas-vindas
- `/add_rule [regra]` - Adicionar regras dinamicamente
- `/rules` - Exibir regras formatadas
- Welcome automático para novos membros

### 🛡️ Moderação Automática Reforçada
- **Anti-Link**: Banco de dados de padrões banidos
- **Anti-Spam**: Detecção de flood, repetição, excesso de caps/emojis
- **Anti-Mídia**: Configurável para restringir stickers, GIFs, etc.
- Ações automáticas: deleção + warn, mute após X warns

### 📝 Logging e Transparência
- **Canal de Log**: Todas as ações moderativas logadas em canal configurável
- **Log em arquivo**: `sysadminbot.log` com timestamps e níveis
- Transparência total das ações administrativas

## 📦 Instalação

### Pré-requisitos
- Python 3.8+
- Token do bot do Telegram (obtido via [@BotFather](https://t.me/BotFather))

### 1. Clone o repositório
```bash
git clone <repository-url>
cd sysadmin-bot
```

### 2. Instale as dependências
```bash
pip install -r requirements.txt
```

### 3. Configure o bot

#### Opção A: Variável de ambiente (Recomendado)
```bash
export BOT_TOKEN="seu_token_aqui"
export ADMIN_IDS="12345678,87654321"  # IDs dos administradores
```

#### Opção B: Arquivo config.json
```json
{
    "BOT_TOKEN": "seu_token_aqui",
    "ADMIN_IDS": [12345678, 87654321],
    "LOG_CHANNEL_ID": null
}
```

### 4. Execute o bot
```bash
python sysadmin_bot.py
```

## 🎯 Uso

### Comandos de Administração
```
/warn @usuario Spam no chat
/ban @usuario Violação das regras --del-days 1
/mute @usuario 1h Comportamento inadequado
/info @usuario
/broadcast Mensagem importante para todos
```

### Comandos Públicos
```
/stats
/rep_top 10
/msg_top 5
/vip
/rules
```

### Configuração de Regras
```
/set_welcome Olá {name}! Bem-vindo ao grupo! 🎉
/add_rule Não é permitido spam no chat
/add_rule Respeite todos os membros
```

## 🗄️ Banco de Dados

O bot utiliza SQLite com as seguintes tabelas:
- `users` - Informações dos usuários
- `warns` - Histórico de advertências
- `group_settings` - Configurações por grupo
- `blacklisted_links` - Padrões de links banidos

## 📁 Estrutura do Projeto

```
sysadmin-bot/
├── sysadmin_bot.py      # Código principal
├── config.json          # Configuração (opcional)
├── requirements.txt     # Dependências
├── README.md           # Este arquivo
├── sysadmin_bot.db     # Banco de dados (criado automaticamente)
└── sysadminbot.log     # Logs (criado automaticamente)
```

## 🔒 Segurança

- Verificação rigorosa de permissões de administrador
- Validação de entrada em todos os comandos
- Logs detalhados de todas as ações
- Sistema de warns com limite configurável

## 🐛 Debug e Troubleshooting

### Verificação do Token
O bot inclui uma função de debug obrigatória que:
1. Faz uma chamada HTTP para `https://api.telegram.org/bot<TOKEN>/getMe`
2. Verifica se a resposta é 200 OK
3. Valida se o JSON contém `"ok": true`
4. Exibe informações do bot (nome, username, ID)

### Logs
- **Arquivo**: `sysadminbot.log` com timestamps
- **Canal**: Configurável via `LOG_CHANNEL_ID`
- **Níveis**: INFO, WARNING, ERROR

### Problemas Comuns
1. **Token inválido**: Verifique se o token está correto
2. **Sem permissões**: Adicione o bot como administrador do grupo
3. **Erro de banco**: Verifique permissões de escrita no diretório

## 🤝 Contribuição

1. Fork o projeto
2. Crie uma branch para sua feature (`git checkout -b feature/AmazingFeature`)
3. Commit suas mudanças (`git commit -m 'Add some AmazingFeature'`)
4. Push para a branch (`git push origin feature/AmazingFeature`)
5. Abra um Pull Request

## 📄 Licença

Este projeto está sob a licença MIT. Veja o arquivo `LICENSE` para mais detalhes.

## 🆘 Suporte

Para suporte e dúvidas:
- Abra uma issue no GitHub
- Verifique os logs em `sysadminbot.log`
- Use `/help` no bot para ver todos os comandos

---

**Desenvolvido com ❤️ para a comunidade Telegram**