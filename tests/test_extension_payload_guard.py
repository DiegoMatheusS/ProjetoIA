from src.extension.payload_guard import (
    extension_registration_issues,
    sanitize_extension_hardware_payload,
)


def _gpu(**spec):
    return {
        "nome": "Placa de Video RTX 5080 MSI Ventus",
        "marca": "MSI",
        "modelo": "RTX 5080 Ventus",
        "especificacaoPlacaVideo": {"gpu": "RTX 5080", **spec},
    }


def test_gpu_impossible_length_is_dropped_so_it_is_not_sent():
    out = sanitize_extension_hardware_payload("PLACA_VIDEO", _gpu(comprimentoMm=2_300_000))
    assert "comprimentoMm" not in out["especificacaoPlacaVideo"]
    issues = extension_registration_issues("PLACA_VIDEO", out)
    assert any("comprimentoMm" in item for item in issues)


def test_gpu_plausible_dimensions_are_kept():
    out = sanitize_extension_hardware_payload(
        "PLACA_VIDEO", _gpu(comprimentoMm=304, alturaMm=140, espessuraMm=50)
    )
    spec = out["especificacaoPlacaVideo"]
    assert (spec["comprimentoMm"], spec["alturaMm"], spec["espessuraMm"]) == (304, 140, 50)


def test_gpu_missing_length_goes_to_review_and_valid_length_passes():
    assert any(
        "comprimentoMm" in i
        for i in extension_registration_issues("PLACA_VIDEO", _gpu())
    )
    assert extension_registration_issues("PLACA_VIDEO", _gpu(comprimentoMm=304)) == []
