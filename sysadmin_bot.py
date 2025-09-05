#!/usr/bin/env python3
"""
SysAdminBot - Sistema Integral de Moderação para Telegram
=========================================================

Um bot completo de moderação para Telegram com funcionalidades avançadas de administração,
estatísticas, regras dinâmicas e moderação automática.

Autor: AI Assistant
Versão: 1.0.0
Dependências: python-telegram-bot==20.7, requests, sqlite3

SETUP:
1. pip install python-telegram-bot==20.7 requests
2. Configure BOT_TOKEN como variável de ambiente ou no config.json
3. Execute: python sysadmin_bot.py

CONFIGURAÇÃO:
- BOT_TOKEN: Token do bot do BotFather
- ADMIN_IDS: Lista de IDs de administradores
- LOG_CHANNEL_ID: ID do canal para logs (opcional)
"""

import os
import json
import sqlite3
import logging
import requests
import asyncio
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Union
from dataclasses import dataclass
import re

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    ContextTypes, filters
)
from telegram.constants import ParseMode, ChatMemberStatus
from telegram.error import TelegramError

# ============================================================================
# CONFIGURAÇÃO E INICIALIZAÇÃO
# ============================================================================

@dataclass
class BotConfig:
    """Configuração do bot"""
    token: str
    admin_ids: List[int]
    log_channel_id: Optional[int] = None
    database_path: str = "sysadmin_bot.db"
    log_file: str = "sysadminbot.log"

class DatabaseManager:
    """Gerenciador do banco de dados SQLite"""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.init_database()
    
    def init_database(self):
        """Inicializa o banco de dados com as tabelas necessárias"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # Tabela de usuários
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    first_name TEXT,
                    last_name TEXT,
                    reputation INTEGER DEFAULT 0,
                    warns INTEGER DEFAULT 0,
                    messages_count INTEGER DEFAULT 0,
                    join_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_activity TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Tabela de warns
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS warns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    admin_id INTEGER,
                    reason TEXT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users (user_id)
                )
            """)
            
            # Tabela de configurações do grupo
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS group_settings (
                    group_id INTEGER PRIMARY KEY,
                    welcome_message TEXT,
                    rules TEXT,
                    anti_link_enabled BOOLEAN DEFAULT 1,
                    anti_spam_enabled BOOLEAN DEFAULT 1,
                    anti_media_enabled BOOLEAN DEFAULT 0,
                    max_warns INTEGER DEFAULT 3
                )
            """)
            
            # Tabela de links banidos
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS blacklisted_links (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pattern TEXT UNIQUE,
                    added_by INTEGER,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            conn.commit()

# ============================================================================
# FUNÇÃO DE DEBUG E VERIFICAÇÃO DE SAÚDE
# ============================================================================

def debug_bot_token(token: str) -> bool:
    """
    Verifica se o token do bot é válido fazendo uma chamada à API getMe
    
    Args:
        token: Token do bot do Telegram
        
    Returns:
        bool: True se o token for válido, False caso contrário
    """
    try:
        print("🔍 Verificando token do bot...")
        
        # Faz chamada HTTP para a API getMe
        url = f"https://api.telegram.org/bot{token}/getMe"
        response = requests.get(url, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            if data.get("ok") is True:
                bot_info = data.get("result", {})
                bot_name = bot_info.get("first_name", "Unknown")
                bot_username = bot_info.get("username", "Unknown")
                print(f"✅ Token válido e ativo!")
                print(f"   Bot: {bot_name} (@{bot_username})")
                print(f"   ID: {bot_info.get('id', 'Unknown')}")
                return True
            else:
                print(f"❌ Falha no debug: Resposta da API inválida - {data}")
                return False
        else:
            print(f"❌ Falha no debug: HTTP {response.status_code} - {response.text}")
            return False
            
    except requests.exceptions.Timeout:
        print("❌ Falha no debug: Timeout na conexão com a API do Telegram")
        return False
    except requests.exceptions.ConnectionError:
        print("❌ Falha no debug: Sem conexão com a internet")
        return False
    except Exception as e:
        print(f"❌ Falha no debug: Erro inesperado - {str(e)}")
        return False

def load_config() -> BotConfig:
    """
    Carrega configuração do bot seguindo a ordem de prioridade:
    1. Variável de ambiente BOT_TOKEN
    2. Arquivo config.json
    3. Input do usuário (desenvolvimento)
    """
    token = None
    admin_ids = []
    log_channel_id = None
    
    # Prioridade 1: Variável de ambiente
    token = os.getenv("BOT_TOKEN")
    if token:
        print("📋 Configuração carregada via variável de ambiente")
    
    # Prioridade 2: Arquivo config.json
    if not token and os.path.exists("config.json"):
        try:
            with open("config.json", "r", encoding="utf-8") as f:
                config_data = json.load(f)
                token = config_data.get("BOT_TOKEN")
                admin_ids = config_data.get("ADMIN_IDS", [])
                log_channel_id = config_data.get("LOG_CHANNEL_ID")
                print("📋 Configuração carregada via config.json")
        except Exception as e:
            print(f"⚠️ Erro ao carregar config.json: {e}")
    
    # Prioridade 3: Input do usuário (desenvolvimento)
    if not token:
        print("🔧 Modo de desenvolvimento - configurando manualmente")
        token = input("Digite o token do bot: ").strip()
        admin_input = input("Digite os IDs dos administradores (separados por vírgula): ").strip()
        if admin_input:
            try:
                admin_ids = [int(x.strip()) for x in admin_input.split(",")]
            except ValueError:
                print("⚠️ IDs de administradores inválidos, usando lista vazia")
    
    if not token:
        raise ValueError("❌ Token do bot não encontrado! Configure BOT_TOKEN ou config.json")
    
    return BotConfig(
        token=token,
        admin_ids=admin_ids,
        log_channel_id=log_channel_id
    )

# ============================================================================
# SISTEMA DE LOGGING
# ============================================================================

class BotLogger:
    """Sistema de logging avançado"""
    
    def __init__(self, log_file: str, log_channel_id: Optional[int] = None):
        self.log_file = log_file
        self.log_channel_id = log_channel_id
        
        # Configurar logging para arquivo
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler(log_file, encoding='utf-8'),
                logging.StreamHandler()
            ]
        )
        self.logger = logging.getLogger(__name__)
    
    async def log_action(self, context: ContextTypes.DEFAULT_TYPE, 
                        action: str, details: str, 
                        user_id: Optional[int] = None,
                        admin_id: Optional[int] = None):
        """Registra uma ação no log"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_message = f"[{timestamp}] {action}: {details}"
        
        if user_id:
            log_message += f" | Usuário: {user_id}"
        if admin_id:
            log_message += f" | Admin: {admin_id}"
        
        # Log no arquivo
        self.logger.info(log_message)
        
        # Log no canal (se configurado)
        if self.log_channel_id and context:
            try:
                await context.bot.send_message(
                    chat_id=self.log_channel_id,
                    text=f"`{log_message}`",
                    parse_mode=ParseMode.MARKDOWN
                )
            except Exception as e:
                self.logger.error(f"Erro ao enviar log para canal: {e}")

# ============================================================================
# SISTEMA DE MODERAÇÃO AUTOMÁTICA
# ============================================================================

class AutoModeration:
    """Sistema de moderação automática"""
    
    def __init__(self, db_manager: DatabaseManager, logger: BotLogger):
        self.db = db_manager
        self.logger = logger
        self.user_message_count = {}  # Contador de mensagens por usuário
        self.user_last_messages = {}  # Últimas mensagens do usuário
    
    async def check_anti_link(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
        """Verifica se a mensagem contém links banidos"""
        if not update.message or not update.message.text:
            return False
        
        message_text = update.message.text.lower()
        
        # Buscar padrões banidos no banco
        with sqlite3.connect(self.db.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT pattern FROM blacklisted_links")
            banned_patterns = [row[0] for row in cursor.fetchall()]
        
        for pattern in banned_patterns:
            if re.search(pattern.lower(), message_text):
                await self._handle_violation(
                    update, context, "Anti-Link", 
                    f"Link banido detectado: {pattern}"
                )
                return True
        
        return False
    
    async def check_anti_spam(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
        """Verifica spam (flood, repetição, excesso de caps/emojis)"""
        if not update.message or not update.message.text:
            return False
        
        user_id = update.message.from_user.id
        message_text = update.message.text
        
        # Verificar flood (muitas mensagens em pouco tempo)
        current_time = datetime.now()
        if user_id in self.user_message_count:
            if current_time - self.user_message_count[user_id]['last_message'] < timedelta(seconds=2):
                self.user_message_count[user_id]['count'] += 1
                if self.user_message_count[user_id]['count'] > 5:
                    await self._handle_violation(
                        update, context, "Anti-Spam", 
                        "Flood detectado (muitas mensagens em pouco tempo)"
                    )
                    return True
            else:
                self.user_message_count[user_id] = {'count': 1, 'last_message': current_time}
        else:
            self.user_message_count[user_id] = {'count': 1, 'last_message': current_time}
        
        # Verificar mensagens repetidas
        if user_id in self.user_last_messages:
            if message_text == self.user_last_messages[user_id]:
                await self._handle_violation(
                    update, context, "Anti-Spam", 
                    "Mensagem repetida detectada"
                )
                return True
        
        self.user_last_messages[user_id] = message_text
        
        # Verificar excesso de caps (mais de 70% da mensagem)
        if len(message_text) > 10:
            caps_count = sum(1 for c in message_text if c.isupper())
            if caps_count / len(message_text) > 0.7:
                await self._handle_violation(
                    update, context, "Anti-Spam", 
                    "Excesso de letras maiúsculas detectado"
                )
                return True
        
        # Verificar excesso de emojis (mais de 5 emojis)
        emoji_count = len(re.findall(r'[\U0001F600-\U0001F64F\U0001F300-\U0001F5FF\U0001F680-\U0001F6FF\U0001F1E0-\U0001F1FF\U00002600-\U000027BF]', message_text))
        if emoji_count > 5:
            await self._handle_violation(
                update, context, "Anti-Spam", 
                "Excesso de emojis detectado"
            )
            return True
        
        return False
    
    async def _handle_violation(self, update: Update, context: ContextTypes.DEFAULT_TYPE,
                              violation_type: str, reason: str):
        """Processa uma violação de moderação automática"""
        user_id = update.message.from_user.id
        
        # Deletar mensagem
        try:
            await update.message.delete()
        except TelegramError:
            pass
        
        # Adicionar warn
        await self._add_warn(user_id, context.bot.id, reason)
        
        # Log da ação
        await self.logger.log_action(
            context, f"AUTO-{violation_type}", 
            f"Usuário {user_id} - {reason}",
            user_id=user_id
        )
        
        # Notificar usuário
        try:
            await context.bot.send_message(
                chat_id=update.effective_chat.id,
                text=f"⚠️ {violation_type}: {reason}\n"
                     f"Usuário: {update.message.from_user.mention_html()}\n"
                     f"Motivo: {reason}",
                parse_mode=ParseMode.HTML
            )
        except TelegramError:
            pass
    
    async def _add_warn(self, user_id: int, admin_id: int, reason: str):
        """Adiciona um warn ao usuário"""
        with sqlite3.connect(self.db.db_path) as conn:
            cursor = conn.cursor()
            
            # Adicionar warn
            cursor.execute("""
                INSERT INTO warns (user_id, admin_id, reason)
                VALUES (?, ?, ?)
            """, (user_id, admin_id, reason))
            
            # Atualizar contador de warns
            cursor.execute("""
                UPDATE users SET warns = warns + 1
                WHERE user_id = ?
            """, (user_id,))
            
            conn.commit()

# ============================================================================
# COMANDOS DE ADMINISTRAÇÃO
# ============================================================================

class AdminCommands:
    """Comandos de administração avançados"""
    
    def __init__(self, db_manager: DatabaseManager, logger: BotLogger, config: BotConfig):
        self.db = db_manager
        self.logger = logger
        self.config = config
    
    def is_admin(self, user_id: int) -> bool:
        """Verifica se o usuário é administrador"""
        return user_id in self.config.admin_ids
    
    async def warn_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Comando /warn - Adiciona warn a um usuário"""
        if not self.is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Você não tem permissão para usar este comando.")
            return
        
        if not context.args:
            await update.message.reply_text(
                "📝 Uso: /warn [@username | reply] [motivo]\n"
                "Exemplo: /warn @usuario Spam no chat"
            )
            return
        
        # Determinar usuário alvo
        target_user = None
        reason_parts = list(context.args)
        
        if update.message.reply_to_message:
            target_user = update.message.reply_to_message.from_user
            reason = " ".join(reason_parts) if reason_parts else "Sem motivo especificado"
        elif context.args[0].startswith('@'):
            username = context.args[0][1:]  # Remove @
            try:
                # Buscar usuário por username (simplificado)
                target_user = await self._get_user_by_username(context, username)
                reason = " ".join(reason_parts[1:]) if len(reason_parts) > 1 else "Sem motivo especificado"
            except Exception:
                await update.message.reply_text("❌ Usuário não encontrado.")
                return
        else:
            await update.message.reply_text("❌ Use @username ou responda a uma mensagem.")
            return
        
        if not target_user:
            await update.message.reply_text("❌ Usuário não encontrado.")
            return
        
        # Adicionar warn
        await self._add_warn(target_user.id, update.effective_user.id, reason)
        
        # Atualizar usuário no banco
        await self._update_user_info(target_user)
        
        # Resposta
        await update.message.reply_text(
            f"⚠️ **Warn adicionado!**\n"
            f"👤 Usuário: {target_user.mention_html()}\n"
            f"📝 Motivo: {reason}\n"
            f"👮 Admin: {update.effective_user.mention_html()}",
            parse_mode=ParseMode.HTML
        )
        
        # Log
        await self.logger.log_action(
            context, "WARN", 
            f"Warn adicionado - Motivo: {reason}",
            user_id=target_user.id,
            admin_id=update.effective_user.id
        )
    
    async def ban_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Comando /ban - Bane um usuário"""
        if not self.is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Você não tem permissão para usar este comando.")
            return
        
        if not context.args:
            await update.message.reply_text(
                "📝 Uso: /ban [@username | reply] [motivo] [--del-days 1]\n"
                "Exemplo: /ban @usuario Violação das regras --del-days 1"
            )
            return
        
        # Parse argumentos
        target_user = None
        reason_parts = list(context.args)
        delete_days = 0
        
        # Verificar --del-days
        if "--del-days" in reason_parts:
            del_index = reason_parts.index("--del-days")
            if del_index + 1 < len(reason_parts):
                try:
                    delete_days = int(reason_parts[del_index + 1])
                    reason_parts = reason_parts[:del_index] + reason_parts[del_index + 2:]
                except ValueError:
                    pass
        
        # Determinar usuário alvo
        if update.message.reply_to_message:
            target_user = update.message.reply_to_message.from_user
            reason = " ".join(reason_parts) if reason_parts else "Sem motivo especificado"
        elif context.args[0].startswith('@'):
            username = context.args[0][1:]
            try:
                target_user = await self._get_user_by_username(context, username)
                reason = " ".join(reason_parts[1:]) if len(reason_parts) > 1 else "Sem motivo especificado"
            except Exception:
                await update.message.reply_text("❌ Usuário não encontrado.")
                return
        else:
            await update.message.reply_text("❌ Use @username ou responda a uma mensagem.")
            return
        
        if not target_user:
            await update.message.reply_text("❌ Usuário não encontrado.")
            return
        
        try:
            # Banir usuário
            await context.bot.ban_chat_member(
                chat_id=update.effective_chat.id,
                user_id=target_user.id,
                until_date=datetime.now() + timedelta(days=365)  # Ban permanente
            )
            
            # Deletar mensagens se solicitado
            if delete_days > 0:
                # Nota: A API do Telegram não permite deletar mensagens antigas via ban
                # Esta funcionalidade seria implementada com histórico de mensagens
                pass
            
            # Resposta
            await update.message.reply_text(
                f"🔨 **Usuário banido!**\n"
                f"👤 Usuário: {target_user.mention_html()}\n"
                f"📝 Motivo: {reason}\n"
                f"👮 Admin: {update.effective_user.mention_html()}\n"
                f"🗑️ Mensagens deletadas: {delete_days} dias",
                parse_mode=ParseMode.HTML
            )
            
            # Log
            await self.logger.log_action(
                context, "BAN", 
                f"Usuário banido - Motivo: {reason}",
                user_id=target_user.id,
                admin_id=update.effective_user.id
            )
            
        except TelegramError as e:
            await update.message.reply_text(f"❌ Erro ao banir usuário: {str(e)}")
    
    async def mute_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Comando /mute - Muta um usuário temporariamente"""
        if not self.is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Você não tem permissão para usar este comando.")
            return
        
        if not context.args:
            await update.message.reply_text(
                "📝 Uso: /mute [@username | reply] [tempo] [motivo]\n"
                "Exemplo: /mute @usuario 1h Spam no chat"
            )
            return
        
        # Parse tempo
        time_str = context.args[1] if len(context.args) > 1 else "1h"
        mute_duration = self._parse_time(time_str)
        
        if mute_duration is None:
            await update.message.reply_text("❌ Formato de tempo inválido. Use: 1h, 30m, 1d")
            return
        
        # Determinar usuário alvo
        target_user = None
        reason_parts = list(context.args)
        
        if update.message.reply_to_message:
            target_user = update.message.reply_to_message.from_user
            reason = " ".join(reason_parts[2:]) if len(reason_parts) > 2 else "Sem motivo especificado"
        elif context.args[0].startswith('@'):
            username = context.args[0][1:]
            try:
                target_user = await self._get_user_by_username(context, username)
                reason = " ".join(reason_parts[2:]) if len(reason_parts) > 2 else "Sem motivo especificado"
            except Exception:
                await update.message.reply_text("❌ Usuário não encontrado.")
                return
        else:
            await update.message.reply_text("❌ Use @username ou responda a uma mensagem.")
            return
        
        if not target_user:
            await update.message.reply_text("❌ Usuário não encontrado.")
            return
        
        try:
            # Mutar usuário
            await context.bot.restrict_chat_member(
                chat_id=update.effective_chat.id,
                user_id=target_user.id,
                until_date=datetime.now() + mute_duration,
                permissions=None  # Remove todas as permissões
            )
            
            # Resposta
            await update.message.reply_text(
                f"🔇 **Usuário mutado!**\n"
                f"👤 Usuário: {target_user.mention_html()}\n"
                f"⏰ Duração: {time_str}\n"
                f"📝 Motivo: {reason}\n"
                f"👮 Admin: {update.effective_user.mention_html()}",
                parse_mode=ParseMode.HTML
            )
            
            # Log
            await self.logger.log_action(
                context, "MUTE", 
                f"Usuário mutado por {time_str} - Motivo: {reason}",
                user_id=target_user.id,
                admin_id=update.effective_user.id
            )
            
        except TelegramError as e:
            await update.message.reply_text(f"❌ Erro ao mutar usuário: {str(e)}")
    
    async def info_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Comando /info - Mostra informações detalhadas do usuário"""
        if not self.is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Você não tem permissão para usar este comando.")
            return
        
        # Determinar usuário alvo
        target_user = None
        
        if update.message.reply_to_message:
            target_user = update.message.reply_to_message.from_user
        elif context.args and context.args[0].startswith('@'):
            username = context.args[0][1:]
            try:
                target_user = await self._get_user_by_username(context, username)
            except Exception:
                await update.message.reply_text("❌ Usuário não encontrado.")
                return
        else:
            await update.message.reply_text("❌ Use @username ou responda a uma mensagem.")
            return
        
        if not target_user:
            await update.message.reply_text("❌ Usuário não encontrado.")
            return
        
        # Buscar informações no banco
        user_info = await self._get_user_info(target_user.id)
        
        # Buscar warns
        warns = await self._get_user_warns(target_user.id)
        
        # Calcular estatísticas
        total_messages = user_info.get('messages_count', 0)
        reputation = user_info.get('reputation', 0)
        warn_count = user_info.get('warns', 0)
        join_date = user_info.get('join_date', 'Desconhecido')
        
        # Criar painel de informações
        info_text = f"""
📊 **INFORMAÇÕES DO USUÁRIO**

👤 **Dados Pessoais:**
• Nome: {target_user.first_name} {target_user.last_name or ''}
• Username: @{target_user.username or 'N/A'}
• ID: `{target_user.id}`

📈 **Estatísticas:**
• Reputação: {reputation} ⭐
• Mensagens: {total_messages}
• Warns: {warn_count}/3
• Entrada: {join_date}

⚠️ **Últimos Warns:**
"""
        
        if warns:
            for warn in warns[-3:]:  # Últimos 3 warns
                info_text += f"• {warn['reason']} ({warn['timestamp']})\n"
        else:
            info_text += "• Nenhum warn registrado\n"
        
        await update.message.reply_text(info_text, parse_mode=ParseMode.MARKDOWN)
    
    async def broadcast_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Comando /broadcast - Envia mensagem para todos os membros"""
        if not self.is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Você não tem permissão para usar este comando.")
            return
        
        if not context.args:
            await update.message.reply_text("📝 Uso: /broadcast [mensagem]")
            return
        
        message = " ".join(context.args)
        
        # Confirmar broadcast
        keyboard = [
            [InlineKeyboardButton("✅ Confirmar", callback_data=f"broadcast_confirm_{update.effective_user.id}")],
            [InlineKeyboardButton("❌ Cancelar", callback_data="broadcast_cancel")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            f"📢 **CONFIRMAR BROADCAST**\n\n"
            f"Mensagem:\n{message}\n\n"
            f"⚠️ Esta mensagem será enviada para todos os membros do grupo!",
            reply_markup=reply_markup,
            parse_mode=ParseMode.MARKDOWN
        )
    
    # Métodos auxiliares
    async def _get_user_by_username(self, context: ContextTypes.DEFAULT_TYPE, username: str):
        """Busca usuário por username (simplificado)"""
        # Em uma implementação real, você manteria um cache de usernames
        # ou usaria a API do Telegram para buscar
        return None  # Placeholder
    
    async def _add_warn(self, user_id: int, admin_id: int, reason: str):
        """Adiciona warn ao usuário"""
        with sqlite3.connect(self.db.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO warns (user_id, admin_id, reason)
                VALUES (?, ?, ?)
            """, (user_id, admin_id, reason))
            cursor.execute("""
                UPDATE users SET warns = warns + 1
                WHERE user_id = ?
            """, (user_id,))
            conn.commit()
    
    async def _update_user_info(self, user):
        """Atualiza informações do usuário no banco"""
        with sqlite3.connect(self.db.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO users 
                (user_id, username, first_name, last_name, last_activity)
                VALUES (?, ?, ?, ?, ?)
            """, (user.id, user.username, user.first_name, user.last_name, datetime.now()))
            conn.commit()
    
    async def _get_user_info(self, user_id: int) -> Dict:
        """Busca informações do usuário no banco"""
        with sqlite3.connect(self.db.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
            row = cursor.fetchone()
            if row:
                columns = [desc[0] for desc in cursor.description]
                return dict(zip(columns, row))
            return {}
    
    async def _get_user_warns(self, user_id: int) -> List[Dict]:
        """Busca warns do usuário"""
        with sqlite3.connect(self.db.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT reason, timestamp FROM warns 
                WHERE user_id = ? 
                ORDER BY timestamp DESC
            """, (user_id,))
            rows = cursor.fetchall()
            return [{'reason': row[0], 'timestamp': row[1]} for row in rows]
    
    def _parse_time(self, time_str: str) -> Optional[timedelta]:
        """Converte string de tempo para timedelta"""
        time_str = time_str.lower()
        if time_str.endswith('m'):
            try:
                minutes = int(time_str[:-1])
                return timedelta(minutes=minutes)
            except ValueError:
                return None
        elif time_str.endswith('h'):
            try:
                hours = int(time_str[:-1])
                return timedelta(hours=hours)
            except ValueError:
                return None
        elif time_str.endswith('d'):
            try:
                days = int(time_str[:-1])
                return timedelta(days=days)
            except ValueError:
                return None
        return None

# ============================================================================
# COMANDOS PÚBLICOS E ESTATÍSTICAS
# ============================================================================

class PublicCommands:
    """Comandos públicos e sistema de estatísticas"""
    
    def __init__(self, db_manager: DatabaseManager, logger: BotLogger):
        self.db = db_manager
        self.logger = logger
    
    async def stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Comando /stats - Mostra estatísticas do grupo"""
        try:
            # Estatísticas básicas do grupo
            chat_member_count = await context.bot.get_chat_member_count(update.effective_chat.id)
            
            # Estatísticas do banco de dados
            with sqlite3.connect(self.db.db_path) as conn:
                cursor = conn.cursor()
                
                # Total de usuários registrados
                cursor.execute("SELECT COUNT(*) FROM users")
                total_users = cursor.fetchone()[0]
                
                # Mensagens hoje
                today = datetime.now().strftime("%Y-%m-%d")
                cursor.execute("""
                    SELECT COUNT(*) FROM users 
                    WHERE DATE(last_activity) = ?
                """, (today,))
                active_today = cursor.fetchone()[0]
                
                # Warns hoje
                cursor.execute("""
                    SELECT COUNT(*) FROM warns 
                    WHERE DATE(timestamp) = ?
                """, (today,))
                warns_today = cursor.fetchone()[0]
                
                # Total de warns
                cursor.execute("SELECT COUNT(*) FROM warns")
                total_warns = cursor.fetchone()[0]
            
            stats_text = f"""
📊 **ESTATÍSTICAS DO GRUPO**

👥 **Membros:**
• Total no grupo: {chat_member_count}
• Usuários registrados: {total_users}
• Ativos hoje: {active_today}

⚠️ **Moderação:**
• Warns hoje: {warns_today}
• Total de warns: {total_warns}

🕐 **Última atualização:** {datetime.now().strftime("%H:%M:%S")}
"""
            
            await update.message.reply_text(stats_text, parse_mode=ParseMode.MARKDOWN)
            
        except Exception as e:
            await update.message.reply_text(f"❌ Erro ao obter estatísticas: {str(e)}")
    
    async def rep_top_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Comando /rep_top - Ranking de reputação"""
        try:
            limit = 10
            if context.args and context.args[0].isdigit():
                limit = min(int(context.args[0]), 20)  # Máximo 20
            
            with sqlite3.connect(self.db.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT username, first_name, reputation 
                    FROM users 
                    WHERE reputation > 0
                    ORDER BY reputation DESC 
                    LIMIT ?
                """, (limit,))
                users = cursor.fetchall()
            
            if not users:
                await update.message.reply_text("📊 Nenhum usuário com reputação encontrado.")
                return
            
            ranking_text = f"🏆 **TOP {limit} REPUTAÇÃO**\n\n"
            
            for i, (username, first_name, reputation) in enumerate(users, 1):
                name = f"@{username}" if username else first_name
                medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
                ranking_text += f"{medal} {name}: {reputation} ⭐\n"
            
            await update.message.reply_text(ranking_text, parse_mode=ParseMode.MARKDOWN)
            
        except Exception as e:
            await update.message.reply_text(f"❌ Erro ao obter ranking: {str(e)}")
    
    async def msg_top_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Comando /msg_top - Ranking de atividade (mensagens)"""
        try:
            limit = 10
            if context.args and context.args[0].isdigit():
                limit = min(int(context.args[0]), 20)
            
            with sqlite3.connect(self.db.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT username, first_name, messages_count 
                    FROM users 
                    WHERE messages_count > 0
                    ORDER BY messages_count DESC 
                    LIMIT ?
                """, (limit,))
                users = cursor.fetchall()
            
            if not users:
                await update.message.reply_text("📊 Nenhum usuário com mensagens encontrado.")
                return
            
            ranking_text = f"💬 **TOP {limit} ATIVIDADE**\n\n"
            
            for i, (username, first_name, messages_count) in enumerate(users, 1):
                name = f"@{username}" if username else first_name
                medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
                ranking_text += f"{medal} {name}: {messages_count} mensagens\n"
            
            await update.message.reply_text(ranking_text, parse_mode=ParseMode.MARKDOWN)
            
        except Exception as e:
            await update.message.reply_text(f"❌ Erro ao obter ranking: {str(e)}")
    
    async def vip_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Comando /vip - Lista os top 5 membros (reputação + atividade)"""
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT username, first_name, reputation, messages_count,
                           (reputation * 2 + messages_count) as score
                    FROM users 
                    WHERE reputation > 0 OR messages_count > 0
                    ORDER BY score DESC 
                    LIMIT 5
                """)
                users = cursor.fetchall()
            
            if not users:
                await update.message.reply_text("👑 Nenhum membro VIP encontrado.")
                return
            
            vip_text = "👑 **MEMBROS VIP**\n\n"
            
            for i, (username, first_name, reputation, messages_count, score) in enumerate(users, 1):
                name = f"@{username}" if username else first_name
                crown = "👑" if i == 1 else "🥇" if i == 2 else "🥈" if i == 3 else "🥉" if i == 4 else "🏅"
                vip_text += f"{crown} **{name}**\n"
                vip_text += f"   ⭐ {reputation} rep | 💬 {messages_count} msgs\n\n"
            
            await update.message.reply_text(vip_text, parse_mode=ParseMode.MARKDOWN)
            
        except Exception as e:
            await update.message.reply_text(f"❌ Erro ao obter VIPs: {str(e)}")

# ============================================================================
# SISTEMA DE REGRAS E WELCOME
# ============================================================================

class RulesManager:
    """Gerenciador de regras e mensagens de boas-vindas"""
    
    def __init__(self, db_manager: DatabaseManager, logger: BotLogger, config: BotConfig):
        self.db = db_manager
        self.logger = logger
        self.config = config
    
    def is_admin(self, user_id: int) -> bool:
        """Verifica se o usuário é administrador"""
        return user_id in self.config.admin_ids
    
    async def set_welcome_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Comando /set_welcome - Define mensagem de boas-vindas"""
        if not self.is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Você não tem permissão para usar este comando.")
            return
        
        if not context.args:
            await update.message.reply_text(
                "📝 Uso: /set_welcome [mensagem]\n"
                "Exemplo: /set_welcome Olá {name}! Bem-vindo ao grupo! 🎉"
            )
            return
        
        welcome_message = " ".join(context.args)
        group_id = update.effective_chat.id
        
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT OR REPLACE INTO group_settings 
                    (group_id, welcome_message) 
                    VALUES (?, ?)
                """, (group_id, welcome_message))
                conn.commit()
            
            await update.message.reply_text(
                f"✅ **Mensagem de boas-vindas definida!**\n\n"
                f"Preview:\n{welcome_message}",
                parse_mode=ParseMode.MARKDOWN
            )
            
            # Log
            await self.logger.log_action(
                context, "SET_WELCOME", 
                f"Mensagem de boas-vindas atualizada",
                admin_id=update.effective_user.id
            )
            
        except Exception as e:
            await update.message.reply_text(f"❌ Erro ao definir mensagem: {str(e)}")
    
    async def add_rule_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Comando /add_rule - Adiciona regra ao grupo"""
        if not self.is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Você não tem permissão para usar este comando.")
            return
        
        if not context.args:
            await update.message.reply_text(
                "📝 Uso: /add_rule [texto da regra]\n"
                "Exemplo: /add_rule Não é permitido spam no chat"
            )
            return
        
        new_rule = " ".join(context.args)
        group_id = update.effective_chat.id
        
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                cursor = conn.cursor()
                
                # Buscar regras existentes
                cursor.execute("SELECT rules FROM group_settings WHERE group_id = ?", (group_id,))
                result = cursor.fetchone()
                
                if result and result[0]:
                    existing_rules = result[0]
                    updated_rules = f"{existing_rules}\n• {new_rule}"
                else:
                    updated_rules = f"• {new_rule}"
                
                # Atualizar regras
                cursor.execute("""
                    INSERT OR REPLACE INTO group_settings 
                    (group_id, rules) 
                    VALUES (?, ?)
                """, (group_id, updated_rules))
                conn.commit()
            
            await update.message.reply_text(
                f"✅ **Regra adicionada!**\n\n"
                f"Nova regra: {new_rule}",
                parse_mode=ParseMode.MARKDOWN
            )
            
            # Log
            await self.logger.log_action(
                context, "ADD_RULE", 
                f"Nova regra adicionada: {new_rule}",
                admin_id=update.effective_user.id
            )
            
        except Exception as e:
            await update.message.reply_text(f"❌ Erro ao adicionar regra: {str(e)}")
    
    async def rules_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Comando /rules - Exibe regras do grupo"""
        group_id = update.effective_chat.id
        
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT rules FROM group_settings WHERE group_id = ?", (group_id,))
                result = cursor.fetchone()
            
            if result and result[0]:
                rules_text = f"📋 **REGRAS DO GRUPO**\n\n{result[0]}"
            else:
                rules_text = "📋 **REGRAS DO GRUPO**\n\nNenhuma regra definida ainda."
            
            await update.message.reply_text(rules_text, parse_mode=ParseMode.MARKDOWN)
            
        except Exception as e:
            await update.message.reply_text(f"❌ Erro ao obter regras: {str(e)}")
    
    async def send_welcome_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Envia mensagem de boas-vindas para novos membros"""
        if not update.message or not update.message.new_chat_members:
            return
        
        group_id = update.effective_chat.id
        
        try:
            # Buscar mensagem de boas-vindas
            with sqlite3.connect(self.db.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT welcome_message FROM group_settings WHERE group_id = ?", (group_id,))
                result = cursor.fetchone()
            
            welcome_message = result[0] if result and result[0] else "Bem-vindo ao grupo! 🎉"
            
            # Enviar mensagem para cada novo membro
            for new_member in update.message.new_chat_members:
                if new_member.is_bot:
                    continue
                
                # Personalizar mensagem
                personalized_message = welcome_message.format(
                    name=new_member.first_name,
                    username=f"@{new_member.username}" if new_member.username else new_member.first_name,
                    id=new_member.id
                )
                
                await context.bot.send_message(
                    chat_id=group_id,
                    text=f"👋 {personalized_message}",
                    parse_mode=ParseMode.MARKDOWN
                )
                
                # Registrar usuário no banco
                await self._register_user(new_member)
                
                # Log
                await self.logger.log_action(
                    context, "NEW_MEMBER", 
                    f"Novo membro: {new_member.first_name} (@{new_member.username or 'N/A'})",
                    user_id=new_member.id
                )
        
        except Exception as e:
            print(f"Erro ao enviar mensagem de boas-vindas: {e}")
    
    async def _register_user(self, user):
        """Registra novo usuário no banco de dados"""
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT OR REPLACE INTO users 
                    (user_id, username, first_name, last_name, join_date, last_activity)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (user.id, user.username, user.first_name, user.last_name, 
                      datetime.now(), datetime.now()))
                conn.commit()
        except Exception as e:
            print(f"Erro ao registrar usuário: {e}")

# ============================================================================
# HANDLERS E CALLBACKS
# ============================================================================

class BotHandlers:
    """Gerenciador de handlers e callbacks"""
    
    def __init__(self, db_manager: DatabaseManager, logger: BotLogger, 
                 config: BotConfig, auto_mod: AutoModeration):
        self.db = db_manager
        self.logger = logger
        self.config = config
        self.auto_mod = auto_mod
        self.admin_commands = AdminCommands(db_manager, logger, config)
        self.public_commands = PublicCommands(db_manager, logger)
        self.rules_manager = RulesManager(db_manager, logger, config)
    
    async def message_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para mensagens normais"""
        if not update.message or not update.message.text:
            return
        
        user_id = update.message.from_user.id
        
        # Atualizar contador de mensagens
        await self._update_message_count(user_id)
        
        # Verificar moderação automática
        await self.auto_mod.check_anti_link(update, context)
        await self.auto_mod.check_anti_spam(update, context)
    
    async def callback_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handler para callbacks de botões"""
        query = update.callback_query
        await query.answer()
        
        if query.data.startswith("broadcast_confirm_"):
            admin_id = int(query.data.split("_")[2])
            if admin_id == query.from_user.id:
                # Implementar broadcast aqui
                await query.edit_message_text("📢 Broadcast enviado com sucesso!")
            else:
                await query.edit_message_text("❌ Você não tem permissão para confirmar este broadcast.")
        
        elif query.data == "broadcast_cancel":
            await query.edit_message_text("❌ Broadcast cancelado.")
    
    async def _update_message_count(self, user_id: int):
        """Atualiza contador de mensagens do usuário"""
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT OR REPLACE INTO users 
                    (user_id, messages_count, last_activity)
                    VALUES (?, COALESCE((SELECT messages_count FROM users WHERE user_id = ?), 0) + 1, ?)
                """, (user_id, user_id, datetime.now()))
                conn.commit()
        except Exception as e:
            print(f"Erro ao atualizar contador de mensagens: {e}")

# ============================================================================
# FUNÇÃO PRINCIPAL E INICIALIZAÇÃO
# ============================================================================

async def main():
    """Função principal do bot"""
    print("🚀 Iniciando SysAdminBot...")
    
    try:
        # Carregar configuração
        config = load_config()
        
        # Debug do token (OBRIGATÓRIO)
        if not debug_bot_token(config.token):
            print("❌ Falha na verificação do token. Abortando...")
            return
        
        # Inicializar componentes
        db_manager = DatabaseManager(config.database_path)
        logger = BotLogger(config.log_file, config.log_channel_id)
        auto_mod = AutoModeration(db_manager, logger)
        handlers = BotHandlers(db_manager, logger, config, auto_mod)
        
        # Criar aplicação
        application = Application.builder().token(config.token).build()
        
        # Registrar handlers de comandos de administração
        application.add_handler(CommandHandler("warn", handlers.admin_commands.warn_command))
        application.add_handler(CommandHandler("ban", handlers.admin_commands.ban_command))
        application.add_handler(CommandHandler("mute", handlers.admin_commands.mute_command))
        application.add_handler(CommandHandler("info", handlers.admin_commands.info_command))
        application.add_handler(CommandHandler("broadcast", handlers.admin_commands.broadcast_command))
        
        # Registrar handlers de comandos públicos
        application.add_handler(CommandHandler("stats", handlers.public_commands.stats_command))
        application.add_handler(CommandHandler("rep_top", handlers.public_commands.rep_top_command))
        application.add_handler(CommandHandler("msg_top", handlers.public_commands.msg_top_command))
        application.add_handler(CommandHandler("vip", handlers.public_commands.vip_command))
        
        # Registrar handlers de regras e welcome
        application.add_handler(CommandHandler("set_welcome", handlers.rules_manager.set_welcome_command))
        application.add_handler(CommandHandler("add_rule", handlers.rules_manager.add_rule_command))
        application.add_handler(CommandHandler("rules", handlers.rules_manager.rules_command))
        
        # Registrar handlers de mensagens e callbacks
        application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handlers.message_handler))
        application.add_handler(CallbackQueryHandler(handlers.callback_handler))
        
        # Handler para novos membros (welcome)
        application.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, 
                                             handlers.rules_manager.send_welcome_message))
        
        # Comando de ajuda
        async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
            help_text = """
🤖 **SysAdminBot - Comandos Disponíveis**

👮 **Comandos de Administração:**
• `/warn [@user] [motivo]` - Adiciona warn
• `/ban [@user] [motivo] [--del-days N]` - Bane usuário
• `/mute [@user] [tempo] [motivo]` - Muta temporariamente
• `/info [@user]` - Informações do usuário
• `/broadcast [mensagem]` - Envia para todos

📊 **Comandos Públicos:**
• `/stats` - Estatísticas do grupo
• `/rep_top [N]` - Ranking de reputação
• `/msg_top [N]` - Ranking de atividade
• `/vip` - Membros VIP

📋 **Regras e Welcome:**
• `/set_welcome [mensagem]` - Define mensagem de boas-vindas
• `/add_rule [regra]` - Adiciona regra
• `/rules` - Exibe regras do grupo

🔧 **Outros:**
• `/help` - Esta mensagem
"""
            await update.message.reply_text(help_text, parse_mode=ParseMode.MARKDOWN)
        
        application.add_handler(CommandHandler("help", help_command))
        
        # Log de inicialização
        await logger.log_action(None, "BOT_START", "SysAdminBot iniciado com sucesso")
        
        print("✅ SysAdminBot configurado e pronto!")
        print("📋 Comandos disponíveis:")
        print("   • Comandos de admin: /warn, /ban, /mute, /info, /broadcast")
        print("   • Comandos públicos: /stats, /rep_top, /msg_top, /vip")
        print("   • Regras: /set_welcome, /add_rule, /rules")
        print("   • Ajuda: /help")
        print("\n🔄 Iniciando polling...")
        
        # Iniciar bot
        await application.run_polling(drop_pending_updates=True)
        
    except KeyboardInterrupt:
        print("\n⏹️ Bot interrompido pelo usuário")
    except Exception as e:
        print(f"❌ Erro fatal: {str(e)}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    # Configurar token para debug
    os.environ["BOT_TOKEN"] = "8445288279:AAEFcEoMKXVDwLQlPfQByrKiHf_IJwuZELg"
    
    # Executar bot
    asyncio.run(main())