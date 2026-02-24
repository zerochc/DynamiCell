#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
策略知识库管理CLI工具
"""
import click
import json
import sys
import os

# 添加路径
sys.path.append(os.path.join(os.path.dirname(__file__), '..'))

from python.valuecell.strategy_evolution.knowledge_base import StrategyKnowledgeBase
from python.valuecell.strategy_evolution.evolution_engine import EvolutionEngine


@click.group()
def cli():
    """策略知识库管理工具"""
    pass


@cli.command()
def list():
    """列出所有知识条目"""
    kb = StrategyKnowledgeBase()
    
    if not kb.entries:
        click.echo("📚 Knowledge base is empty")
        return
    
    click.echo(f"\n📚 Knowledge Base ({len(kb.entries)} entries)\n")
    click.echo("=" * 80)
    
    for i, entry in enumerate(kb.entries, 1):
        click.echo(f"\n{i}. ID: {entry.id}")
        click.echo(f"   Created: {entry.created_at.strftime('%Y-%m-%d %H:%M:%S')}")
        click.echo(f"   Market: {entry.market_profile.market_regime} | "
                   f"Trend: {entry.market_profile.trend_direction} ({entry.market_profile.trend_score:.1f}) | "
                   f"Vol: {entry.market_profile.volatility_level}")
        click.echo(f"   Performance: PF={entry.performance_metrics.get('profit_factor', 0):.2f}, "
                   f"WR={entry.performance_metrics.get('win_rate', 0):.1f}%")
        click.echo(f"   Usage: {entry.usage_count} times, "
                   f"Confidence: {entry.confidence_score:.2f}")


@cli.command()
@click.argument('entry_id')
def show(entry_id):
    """显示指定条目详情"""
    kb = StrategyKnowledgeBase()
    entry = kb.get_entry(entry_id)
    
    if not entry:
        click.echo(f"❌ Entry '{entry_id}' not found")
        return
    
    click.echo(f"\n{'='*80}")
    click.echo(f"Knowledge Entry: {entry.id}")
    click.echo(f"{'='*80}\n")
    
    click.echo("📊 Market Profile:")
    click.echo(f"  Period: {entry.market_profile.period_start.strftime('%Y-%m-%d %H:%M')} - "
               f"{entry.market_profile.period_end.strftime('%Y-%m-%d %H:%M')}")
    click.echo(f"  Regime: {entry.market_profile.market_regime}")
    click.echo(f"  Trend: {entry.market_profile.trend_direction} (score={entry.market_profile.trend_score:.1f})")
    click.echo(f"  Volatility: {entry.market_profile.volatility_level} (ATR {entry.market_profile.volatility_atr_pct:.2f}%)")
    click.echo(f"  RSI Avg: {entry.market_profile.rsi_avg:.1f}")
    
    click.echo("\n🎯 Optimal Strategy:")
    for key, value in entry.optimal_strategy.items():
        click.echo(f"  {key}: {value}")
    
    click.echo("\n📈 Performance:")
    for key, value in entry.performance_metrics.items():
        click.echo(f "  {key}: {value}")


@cli.command()
@click.argument('entry_id')
@click.confirmation_option(prompt='Are you sure you want to delete this entry?')
def delete(entry_id):
    """删除指定条目"""
    kb = StrategyKnowledgeBase()
    
    if kb.delete_entry(entry_id):
        click.echo(f"✅ Deleted entry: {entry_id}")
    else:
        click.echo(f"❌ Entry not found: {entry_id}")


@cli.command()
def stats():
    """显示知识库统计"""
    kb = StrategyKnowledgeBase()
    stats = kb.get_stats()
    
    click.echo(f"\n📊 Knowledge Base Statistics\n")
    click.echo(f"Total Entries: {stats.get('total_entries', 0)}")
    
    if stats.get('total_entries', 0) > 0:
        click.echo(f"Average Confidence: {stats.get('avg_confidence', 0):.2f}")
        click.echo(f"Average Profit Factor: {stats.get('avg_profit_factor', 0):.2f}")
        click.echo(f"Most Used Entry: {stats.get('most_used', 'N/A')}")
        
        click.echo("\nMarket Regime Distribution:")
        for regime, count in stats.get('regimes', {}).items():
            click.echo(f"  {regime}: {count}")


@cli.command()
def evolve():
    """手动触发策略进化"""
    click.echo("🧬 Starting manual strategy evolution...")
    
    engine = EvolutionEngine()
    success = engine.evolve()
    
    if success:
        click.echo("\n✅ Evolution completed successfully")
    else:
        click.echo("\n❌ Evolution failed or no deployment")


@cli.command()
def status():
    """查看进化系统状态"""
    engine = EvolutionEngine()
    status = engine.get_status()
    
    click.echo(f"\n🧬 Evolution System Status\n")
    click.echo(f"Knowledge Base: {status['knowledge_base'].get('total_entries', 0)} entries")
    click.echo(f"Last Evolution: {status.get('last_evolution', 'Never')}")
    click.echo(f"Next Evolution: {status.get('next_evolution', 'Not scheduled')}")


if __name__ == '__main__':
    cli()
