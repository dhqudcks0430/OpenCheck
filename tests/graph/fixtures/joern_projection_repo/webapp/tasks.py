import argparse
import pickle

import click
from celery import shared_task
from fastapi import APIRouter

router = APIRouter()


@router.get("/a")
async def read_a(q: str):
    return pickle.loads(q)


@shared_task
def job(x):
    return x


@click.command()
@click.option("--n")
def cli(n):
    print(n)


async def asgi_app(scope, receive, send):
    await send({})


def main():
    args = argparse.ArgumentParser().parse_args()
    return args
