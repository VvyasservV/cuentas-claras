"""El restaurante de demo se carga una sola vez por versión y no pisa cambios del dueño."""

from sqlalchemy import func, select

from app import db
from app.modelos import Categoria, Platillo, Restaurante
from demo import cargar


async def test_carga_una_vez_y_archiva_el_menu_viejo(app, datos, menu):
    async with db.fabrica()() as s:
        r = await s.get(Restaurante, datos["restaurante"].id)
        assert await cargar.aplicar(s, r) is True
        await s.commit()
        assert r.nombre == "Brasa Nopal"
        assert r.marca["colores"]["acento"] == "#B5432A"
        vivos = await s.scalar(select(func.count()).select_from(Platillo).where(Platillo.restaurante_id == r.id, Platillo.archivado.is_(False)))
        esperados = sum(len(c["platillos"]) for c in cargar.datos()["menu"])
        assert vivos == esperados
        ocultas = await s.scalar(select(func.count()).select_from(Categoria).where(Categoria.restaurante_id == r.id, Categoria.activa.is_(False)))
        assert ocultas >= 1  # las categorías del menú anterior

        # El dueño cambia el nombre; un nuevo arranque no lo regresa.
        r.nombre = "Mi restaurante"
        await s.commit()
        assert await cargar.aplicar(s, r) is False
        assert r.nombre == "Mi restaurante"


def test_precios_y_marca_validos():
    from app.servicios import marca as marcas

    d = cargar.datos()
    marcas.Marca.model_validate(d["marca"])
    for c in d["menu"]:
        for clave, nombre, descripcion, precio in c["platillos"]:
            assert precio > 0 and len(nombre) <= 120 and len(descripcion) <= 500 and clave
