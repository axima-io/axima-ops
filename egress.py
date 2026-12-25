"""兼容 shim：egress 的真实实现在 axima/egress.py。"""
import os as _os
import sys as _sys
import importlib.util as _u
_p = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), 'axima', 'egress.py')
_name = 'axima.egress'
if _name not in _sys.modules:
    _spec = _u.spec_from_file_location(_name, _p)
    _m = _u.module_from_spec(_spec)
    _sys.modules[_name] = _m
    _spec.loader.exec_module(_m)
else:
    _m = _sys.modules[_name]
for _k, _v in list(vars(_m).items()):
    if not _k.startswith('__'):
        globals()[_k] = _v
