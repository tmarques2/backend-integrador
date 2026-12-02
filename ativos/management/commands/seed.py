"""
Management command that populates the database with fictitious data.

Every run randomizes record counts, proportions and monthly distribution,
so dashboards/charts show different shapes each time.

Usage:
    python manage.py seed               # generate random data
    python manage.py seed --limpar      # delete previous seed data, then generate
    python manage.py seed --so-limpar   # only delete seed data
    python manage.py seed --semente 42  # reproducible run
"""
import random
import secrets
from datetime import timedelta

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from ativos.models import (
    Ativo, Cargo, DenunciaF, GrupoA, ManutencaoA, MovimentacoesA,
    OrdemServico, OSAtivo, OSManutencao, OSSalaLab, OSUser, SalaLab, Usuario,
)

# Markers used to identify (and safely delete) seed records
SEED_EMAIL_DOMAIN = "seed.atlaslab.dev"
SEED_PREFIX = "SEED-"
SEED_TA_START = 9000
SEED_PASSWORD = "Senha@123"

FIRST_NAMES = ["Ana", "Bruno", "Carla", "Diego", "Eduarda", "Felipe", "Gabriela", "Henrique",
               "Isabela", "João", "Larissa", "Marcos", "Natália", "Otávio", "Paula", "Rafael",
               "Sabrina", "Thiago", "Vanessa", "Lucas", "Mariana", "Pedro", "Juliana", "Caio"]
LAST_NAMES = ["Silva", "Souza", "Oliveira", "Santos", "Lima", "Pereira", "Costa", "Ferreira",
              "Almeida", "Ribeiro", "Carvalho", "Gomes", "Martins", "Rocha", "Barbosa"]
GROUPS = [("Informática", "TI"), ("Elétrica", "Manutenção"), ("Mecânica", "Produção"),
          ("Automação", "Engenharia"), ("Mobiliário", "Administrativo"),
          ("Metrologia", "Qualidade"), ("Eletrônica", "Engenharia"), ("Audiovisual", "Ensino")]
GROUP_TYPES = ["Equipamento", "Ferramenta", "Instrumento", "Mobiliário", "Periférico"]
ROOMS = ["Laboratório de Informática", "Laboratório de Elétrica", "Oficina Mecânica",
         "Laboratório de Automação", "Sala de Aula", "Laboratório de Metrologia",
         "Laboratório de Eletrônica", "Almoxarifado", "Auditório", "Laboratório CNC"]
ASSETS = {
    "Informática": ["Notebook Dell", "Desktop Lenovo", "Monitor 24\"", "Switch 24 portas", "Impressora"],
    "Elétrica": ["Multímetro", "Alicate amperímetro", "Bancada didática", "Fonte DC"],
    "Mecânica": ["Torno mecânico", "Furadeira de bancada", "Esmerilhadeira", "Morsa"],
    "Automação": ["CLP Siemens", "Inversor de frequência", "Kit pneumático", "IHM"],
    "Mobiliário": ["Cadeira giratória", "Mesa de escritório", "Armário de aço"],
    "Metrologia": ["Paquímetro digital", "Micrômetro", "Relógio comparador"],
    "Eletrônica": ["Osciloscópio", "Gerador de funções", "Estação de solda"],
    "Audiovisual": ["Projetor Epson", "Caixa de som", "Câmera de documentos"],
}
MAINT_TYPES = ["Preventiva", "Corretiva", "Preditiva"]
PRIORITIES = ["Baixa", "Média", "Alta", "Crítica"]
SEVERITIES = ["Leve", "Moderada", "Grave"]
OS_TITLES = ["Troca de peça", "Revisão geral", "Falha elétrica", "Calibração", "Limpeza técnica",
             "Atualização de software", "Ruído anormal", "Equipamento não liga", "Ajuste mecânico"]
REPORT_TYPES = ["Dano físico", "Mau uso", "Furto", "Risco elétrico", "Equipamento ausente"]
MOVE_REASONS = ["Aula prática", "Manutenção externa", "Evento", "Empréstimo", "Remanejamento"]


def weighted_random_weights(n):
    """Return n random weights with high variance (good for uneven charts)."""
    return [random.uniform(0.2, 3.0) ** 2 for _ in range(n)]


class Command(BaseCommand):
    """Populate the database with randomized fictitious data."""

    help = "Gera dados fictícios com quantidades e distribuições aleatórias."

    def add_arguments(self, parser):
        parser.add_argument("--limpar", action="store_true", help="Apaga dados seed antes de gerar.")
        parser.add_argument("--so-limpar", action="store_true", help="Apenas apaga os dados seed.")
        parser.add_argument("--semente", type=int, default=None, help="Semente para reproduzir.")

    # ------------------------------------------------------------------ helpers
    def rand_dt(self, month_weights):
        """Random datetime in the last 12 months, biased by per-month weights."""
        month = random.choices(range(12), weights=month_weights)[0]
        return self.now - timedelta(days=month * 30 + random.randint(0, 29),
                                    hours=random.randint(0, 23), minutes=random.randint(0, 59))

    # ------------------------------------------------------------------ cleanup
    def clear(self):
        """Delete only records created by this command (identified by markers)."""
        seed_users = Usuario.objects.filter(email__endswith=f"@{SEED_EMAIL_DOMAIN}")
        OrdemServico.objects.filter(responsavel__in=seed_users).delete()
        MovimentacoesA.objects.filter(usuario__in=seed_users).delete()
        DenunciaF.objects.filter(usuario__in=seed_users).delete()
        Ativo.objects.filter(qr_code__startswith=SEED_PREFIX).delete()
        ManutencaoA.objects.filter(numero_tag__startswith=SEED_PREFIX).delete()
        SalaLab.objects.filter(numero_ta__gte=SEED_TA_START).delete()
        GrupoA.objects.filter(numero_ta__gte=SEED_TA_START).delete()
        count, _ = seed_users.delete()
        self.stdout.write(self.style.WARNING(f"Dados seed removidos ({count} usuários)."))

    # ------------------------------------------------------------------ main
    @transaction.atomic
    def handle(self, *args, **opts):
        if opts["semente"] is not None:
            random.seed(opts["semente"])
        if opts["limpar"] or opts["so_limpar"]:
            self.clear()
            if opts["so_limpar"]:
                return

        self.now = timezone.now()
        months = weighted_random_weights(12)  # shared monthly "seasonality"
        pwd_hash = make_password(SEED_PASSWORD)  # hash once (bcrypt is slow)
        summary = {}

        # Users: random count and random role proportions
        cargo_w = [random.uniform(0.5, 2), random.uniform(2, 5), random.uniform(4, 10)]
        users = Usuario.objects.bulk_create([
            Usuario(
                nome=f"{(fn := random.choice(FIRST_NAMES))} {(ln := random.choice(LAST_NAMES))}",
                email=f"{fn.lower()}.{ln.lower()}.{secrets.token_hex(3)}@{SEED_EMAIL_DOMAIN}"
                      .replace("ã", "a").replace("á", "a").replace("ô", "o").replace("é", "e"),
                cargo=random.choices([Cargo.ADMINISTRADOR, Cargo.TECNICO, Cargo.COLABORADOR], cargo_w)[0],
                senha=pwd_hash,
                criado_em=self.rand_dt(months),
            ) for _ in range(random.randint(15, 40))
        ])
        users = list(Usuario.objects.filter(email__endswith=f"@{SEED_EMAIL_DOMAIN}"))
        staff = [u for u in users if u.cargo != Cargo.COLABORADOR] or users
        summary["Usuários"] = len(users)

        # Asset groups
        groups = [GrupoA.objects.create(nome=n, setor=s, tipo=random.choice(GROUP_TYPES),
                                        numero_ta=SEED_TA_START + i)
                  for i, (n, s) in enumerate(random.sample(GROUPS, random.randint(4, len(GROUPS))))]
        summary["Grupos"] = len(groups)

        # Rooms / labs
        rooms = [SalaLab.objects.create(
                    nome=f"{name} {random.randint(1, 3)}{random.randint(0, 9):02d}",
                    numero_ta=SEED_TA_START + i,
                    localizacao=f"Bloco {random.choice('ABCDE')} - {random.randint(1, 3)}º andar",
                    descricao="Ambiente gerado para testes.",
                    responsavel=random.choice(staff))
                 for i, name in enumerate(random.choices(ROOMS, k=random.randint(6, 14)))]
        summary["Salas"] = len(rooms)

        # Assets: uneven distribution across groups and rooms
        g_w, r_w = weighted_random_weights(len(groups)), weighted_random_weights(len(rooms))
        active_rate = random.uniform(0.7, 0.95)
        assets = []
        for _ in range(random.randint(60, 200)):
            g = random.choices(groups, g_w)[0]
            origin = random.choices(rooms, r_w)[0]
            assets.append(Ativo(
                nome=random.choice(ASSETS[g.nome]), grupo=g,
                qr_code=f"{SEED_PREFIX}{secrets.token_hex(8).upper()}",  # bulk_create skips save()
                status=random.random() < active_rate,
                local_origem=origin,
                local_atual=origin if random.random() < 0.8 else random.choice(rooms),
                descricao=f"Patrimônio {random.randint(10000, 99999)}",
                criado_em=self.rand_dt(months)))
        Ativo.objects.bulk_create(assets)
        assets = list(Ativo.objects.filter(qr_code__startswith=SEED_PREFIX))
        summary["Ativos"] = len(assets)

        # Maintenances
        mt_w, pr_w = weighted_random_weights(3), weighted_random_weights(4)
        maints = []
        for _ in range(random.randint(20, 70)):
            start = self.rand_dt(months)
            end = start + timedelta(days=random.randint(1, 20))
            maints.append(ManutencaoA(
                tipo=random.choices(MAINT_TYPES, mt_w)[0],
                descricao="Manutenção gerada para testes.",
                data_hora_entrada=start,
                data_hora_prev=start + timedelta(days=random.randint(1, 15)),
                data_hora_saida=end if end < self.now and random.random() < 0.7 else None,
                prioridade=random.choices(PRIORITIES, pr_w)[0],
                gravidade=random.choice(SEVERITIES),
                numero_tag=f"{SEED_PREFIX}{random.randint(1000, 9999)}",
                ultima_manutencao=(start - timedelta(days=random.randint(30, 365))).date()))
        ManutencaoA.objects.bulk_create(maints)
        maints = list(ManutencaoA.objects.filter(numero_tag__startswith=SEED_PREFIX))
        summary["Manutenções"] = len(maints)

        # Service orders + M2M links
        st_choices = [c[0] for c in OrdemServico.Status.choices]
        st_w = weighted_random_weights(len(st_choices))
        links = {OSUser: [], OSSalaLab: [], OSAtivo: [], OSManutencao: []}
        n_os = random.randint(30, 100)
        for _ in range(n_os):
            dt = self.rand_dt(months)
            st = random.choices(st_choices, st_w)[0]
            done = st == OrdemServico.Status.CONCLUIDA
            os_ = OrdemServico.objects.create(
                titulo=random.choice(OS_TITLES), descricao="Ordem gerada para testes.",
                data_hora=dt, status=st, responsavel=random.choice(staff),
                data_termino=(dt + timedelta(days=random.randint(1, 20))).date() if done else None,
                descricao_conclusao="Serviço concluído." if done else None)
            for u in random.sample(users, random.randint(1, 3)):
                links[OSUser].append(OSUser(ordem_servico=os_, usuario=u, data_hora_op=dt))
            links[OSSalaLab].append(OSSalaLab(ordem_servico=os_, sala=random.choice(rooms), data_hora=dt))
            for a in random.sample(assets, random.randint(1, 4)):
                links[OSAtivo].append(OSAtivo(ordem_servico=os_, ativo=a, data_hora=dt))
            if maints and random.random() < 0.5:
                links[OSManutencao].append(OSManutencao(ordem_servico=os_, manutencao=random.choice(maints), data_hora=dt))
        for model, objs in links.items():
            model.objects.bulk_create(objs)
        summary["Ordens de serviço"] = n_os

        # Asset movements
        movs = []
        for _ in range(random.randint(40, 160)):
            dt = self.rand_dt(months)
            movs.append(MovimentacoesA(
                justificativa=random.choice(MOVE_REASONS), local_m=random.choice(rooms).nome,
                contagem_mov_a=random.randint(1, 5), data_hora=dt, data_hora_entrada=dt,
                previsao_data_hora=dt + timedelta(days=random.randint(1, 10)),
                data_hora_saida=dt + timedelta(days=random.randint(1, 10)) if random.random() < 0.6 else None,
                usuario=random.choice(users), ativo=random.choice(assets),
                manutencao=random.choice(maints) if maints and random.random() < 0.2 else None))
        MovimentacoesA.objects.bulk_create(movs)
        summary["Movimentações"] = len(movs)

        # Reports
        rp_w = weighted_random_weights(len(REPORT_TYPES))
        reports = [DenunciaF(descricao="Denúncia gerada para testes.",
                             classificacao=random.choices(REPORT_TYPES, rp_w)[0],
                             usuario=random.choice(users), criado_em=self.rand_dt(months))
                   for _ in range(random.randint(10, 45))]
        DenunciaF.objects.bulk_create(reports)
        summary["Denúncias"] = len(reports)

        for name, total in summary.items():
            self.stdout.write(f"  {name:<20} {total}")
        self.stdout.write(self.style.SUCCESS(f"Seed concluído! Senha dos usuários: {SEED_PASSWORD}"))
