#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <limits.h>

static long long rounded_ratio(long long n, long long d) {
    long long magnitude = n < 0 ? -n : n;
    long long q = magnitude / d, r = magnitude % d;
    if (r >= d - r) ++q;
    return n < 0 ? -q : q;
}

/* Exact fast path for the small integer ratios used in combat.
   Unsupported inputs are handled by the Python reference implementation. */
static PyObject *round_ratio_fast(PyObject *self, PyObject *const *args, Py_ssize_t nargs) {
    if (nargs != 2) {
        PyErr_SetString(PyExc_TypeError, "round_ratio_fast requires two arguments");
        return NULL;
    }
    PyObject *a = args[0], *b = args[1];
    if (!PyLong_CheckExact(a) || !PyLong_CheckExact(b))
        Py_RETURN_NOTIMPLEMENTED;
    long long n = PyLong_AsLongLong(a);
    if (PyErr_Occurred()) { PyErr_Clear(); Py_RETURN_NOTIMPLEMENTED; }
    long long d = PyLong_AsLongLong(b);
    if (PyErr_Occurred()) { PyErr_Clear(); Py_RETURN_NOTIMPLEMENTED; }
    if (d <= 0 || n == LLONG_MIN) Py_RETURN_NOTIMPLEMENTED;
    unsigned long long magnitude = n < 0 ? (unsigned long long)(-n) : (unsigned long long)n;
    unsigned long long divisor = (unsigned long long)d;
    unsigned long long q = magnitude / divisor, r = magnitude % divisor;
    if (r >= divisor - r) ++q;
    return PyLong_FromLongLong(n < 0 ? -(long long)q : (long long)q);
}

static PyObject *adjust_damage_fast(PyObject *self, PyObject *const *args, Py_ssize_t nargs) {
    if (nargs != 3) {
        PyErr_SetString(PyExc_TypeError, "adjust_damage_fast requires three arguments");
        return NULL;
    }
    long long values[3];
    for (int i = 0; i < 3; ++i) {
        if (!PyLong_CheckExact(args[i])) Py_RETURN_NOTIMPLEMENTED;
        values[i] = PyLong_AsLongLong(args[i]);
        if (PyErr_Occurred()) { PyErr_Clear(); Py_RETURN_NOTIMPLEMENTED; }
    }
    long long damage = values[0], vulnerability = values[1], fortified = values[2];
    /* Bound products before arithmetic; unusual values use Python big integers. */
    if (damage < -100000000 || damage > 100000000 ||
        vulnerability < -10000 || vulnerability > 10000 ||
        fortified < -10000 || fortified > 10000) Py_RETURN_NOTIMPLEMENTED;
    long long after = rounded_ratio(damage * (100 + vulnerability), 100);
    long long final = rounded_ratio(after * (100 - fortified), 100);
    return Py_BuildValue("(LL)", after, final);
}

static PyMethodDef methods[] = {
    {"round_ratio_fast", (PyCFunction)(void(*)(void))round_ratio_fast, METH_FASTCALL,
     "Round a small integer ratio exactly."},
    {"adjust_damage_fast", (PyCFunction)(void(*)(void))adjust_damage_fast, METH_FASTCALL,
     "Apply vulnerability and fortified rounding exactly."},
    {NULL, NULL, 0, NULL}
};
static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT, "_twotone_fast", NULL, -1, methods
};
PyMODINIT_FUNC PyInit__twotone_fast(void) { return PyModule_Create(&module); }
